import base64
import io
import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import zipfile
from contextlib import redirect_stderr, redirect_stdout

from pypdf import PdfReader, PdfWriter

from pdfsm import cli, core, web


def make_pdf(n, base=100):
    """A PDF whose page i (0-based) has width base + i, so pages are identifiable."""
    w = PdfWriter()
    for i in range(n):
        w.add_blank_page(width=base + i, height=200)
    buf = io.BytesIO()
    w.write(buf)
    return buf.getvalue()


def widths(data):
    return [int(p.mediabox.width) for p in PdfReader(io.BytesIO(data)).pages]


class ParsePagesTest(unittest.TestCase):
    def test_specs(self):
        cases = {
            "": [0, 1, 2, 3, 4],
            "all": [0, 1, 2, 3, 4],
            "1": [0],
            "1-3": [0, 1, 2],
            "2,4": [1, 3],
            "4-": [3, 4],
            "-2": [0, 1],
            "end": [4],
            "3-1": [2, 1, 0],
            "end-4": [4, 3],
            " 1 - 2 , 5 ": [0, 1, 4],
        }
        for spec, expected in cases.items():
            with self.subTest(spec=spec):
                self.assertEqual(core.parse_pages(spec, 5), expected)

    def test_invalid(self):
        for spec in ["0", "6", "a", "1,,2", "1-9", "x-2"]:
            with self.subTest(spec=spec), self.assertRaises(core.SpecError):
                core.parse_pages(spec, 5)


class MergeSplitTest(unittest.TestCase):
    def test_merge_with_ranges(self):
        a, b = make_pdf(3, 100), make_pdf(4, 200)
        out = core.merge([core.MergeItem(a), core.MergeItem(b, "4,1-2"), core.MergeItem(a, "end")])
        self.assertEqual(widths(out), [100, 101, 102, 203, 200, 201, 102])

    def test_merge_empty(self):
        with self.assertRaises(core.SpecError):
            core.merge([])

    def test_split_each(self):
        parts = core.split(make_pdf(3), mode="each", stem="doc")
        self.assertEqual([n for n, _ in parts], ["doc_1_p1.pdf", "doc_2_p2.pdf", "doc_3_p3.pdf"])
        self.assertEqual([widths(d) for _, d in parts], [[100], [101], [102]])

    def test_split_every(self):
        parts = core.split(make_pdf(5), mode="every", every=2)
        self.assertEqual([widths(d) for _, d in parts], [[100, 101], [102, 103], [104]])
        self.assertEqual(parts[0][0], "part_1_p1-2.pdf")

    def test_split_ranges(self):
        parts = core.split(make_pdf(6), mode="ranges", ranges=["1-2", "", "3,5", "6-"])
        self.assertEqual([widths(d) for _, d in parts], [[100, 101], [102, 104], [105]])

    def test_split_bad_options(self):
        with self.assertRaises(core.SpecError):
            core.split(make_pdf(2), mode="every", every=0)
        with self.assertRaises(core.SpecError):
            core.split(make_pdf(2), mode="ranges", ranges=[])
        with self.assertRaises(core.SpecError):
            core.split(make_pdf(2), mode="bogus")


class CliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name
        self.a = os.path.join(self.d, "a.pdf")
        self.b = os.path.join(self.d, "b.pdf")
        with open(self.a, "wb") as f:
            f.write(make_pdf(3, 100))
        with open(self.b, "wb") as f:
            f.write(make_pdf(4, 200))

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def read(self, path):
        with open(path, "rb") as f:
            return f.read()

    def test_merge(self):
        out = os.path.join(self.d, "out.pdf")
        code, stdout, _ = self.run_cli("merge", "-o", out, self.a + ":2-", self.b + ":1")
        self.assertEqual(code, 0)
        self.assertIn("3 pages", stdout)
        self.assertEqual(widths(self.read(out)), [101, 102, 200])
        # refuses to overwrite without --force
        code, _, err = self.run_cli("merge", "-o", out, self.a)
        self.assertEqual(code, 2)
        self.assertIn("--force", err)
        self.assertEqual(self.run_cli("merge", "-f", "-o", out, self.a)[0], 0)
        self.assertEqual(widths(self.read(out)), [100, 101, 102])

    def test_merge_errors(self):
        out = os.path.join(self.d, "out.pdf")
        code, _, err = self.run_cli("merge", "-o", out, os.path.join(self.d, "missing.pdf"))
        self.assertEqual(code, 2)
        self.assertIn("no such file", err)
        code, _, err = self.run_cli("merge", "-o", out, self.a + ":9")
        self.assertEqual(code, 2)
        self.assertIn("out of range", err)
        self.assertFalse(os.path.exists(out))

    def test_split_modes(self):
        outdir = os.path.join(self.d, "parts")
        self.assertEqual(self.run_cli("split", self.b, "-d", outdir)[0], 0)
        self.assertEqual(sorted(os.listdir(outdir)), [f"b_{i}_p{i}.pdf" for i in range(1, 5)])

        outdir2 = os.path.join(self.d, "chunks")
        self.assertEqual(self.run_cli("split", self.b, "--every", "3", "-d", outdir2, "-p", "x")[0], 0)
        self.assertEqual(sorted(os.listdir(outdir2)), ["x_1_p1-3.pdf", "x_2_p4.pdf"])

        outdir3 = os.path.join(self.d, "ranges")
        self.assertEqual(self.run_cli("split", self.b, "--ranges", "1,3", "2-", "-d", outdir3)[0], 0)
        files = sorted(os.listdir(outdir3))
        self.assertEqual(files, ["b_1_p1-etc.pdf", "b_2_p2-4.pdf"])
        self.assertEqual(widths(self.read(os.path.join(outdir3, files[0]))), [200, 202])

        # second run clashes with existing files
        self.assertEqual(self.run_cli("split", self.b, "-d", outdir)[0], 2)

    def test_info_and_bad_pdf(self):
        code, stdout, _ = self.run_cli("info", self.a)
        self.assertEqual(code, 0)
        self.assertIn("3 pages", stdout)
        junk = os.path.join(self.d, "junk.pdf")
        with open(junk, "wb") as f:
            f.write(b"not a pdf")
        self.assertEqual(self.run_cli("info", junk)[0], 2)


class WebTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = web.make_server("127.0.0.1", 0)
        cls.url = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def post(self, path, payload):
        req = urllib.request.Request(
            self.url + path, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"}
        )
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, r.headers, r.read()
        except urllib.error.HTTPError as e:
            with e:
                return e.code, e.headers, e.read()

    @staticmethod
    def enc(data):
        return base64.b64encode(data).decode()

    def test_index(self):
        with urllib.request.urlopen(self.url + "/") as r:
            self.assertIn(b"PDF split", r.read())

    def test_info(self):
        status, _, body = self.post("/api/info", {"data": self.enc(make_pdf(7))})
        self.assertEqual((status, json.loads(body)), (200, {"pages": 7}))

    def test_merge(self):
        status, headers, body = self.post(
            "/api/merge",
            {"items": [{"data": self.enc(make_pdf(2, 100)), "pages": ""},
                       {"data": self.enc(make_pdf(3, 200)), "pages": "3-2"}]},
        )
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Type"], "application/pdf")
        self.assertEqual(widths(body), [100, 101, 202, 201])

    def test_split(self):
        status, headers, body = self.post(
            "/api/split",
            {"name": "My Doc.pdf", "data": self.enc(make_pdf(5)), "mode": "ranges", "ranges": ["1-2", " 4-"]},
        )
        self.assertEqual(status, 200)
        self.assertIn("My Doc_split.zip", headers["Content-Disposition"])
        zf = zipfile.ZipFile(io.BytesIO(body))
        self.assertEqual(zf.namelist(), ["My Doc_1_p1-2.pdf", "My Doc_2_p4-5.pdf"])
        self.assertEqual(widths(zf.read("My Doc_2_p4-5.pdf")), [103, 104])

    def test_errors(self):
        status, _, body = self.post("/api/split", {"data": self.enc(make_pdf(2)), "mode": "every", "every": "x"})
        self.assertEqual(status, 400)
        self.assertIn("whole number", json.loads(body)["error"])
        status, _, body = self.post("/api/merge", {"items": [{"data": self.enc(make_pdf(2)), "pages": "5"}]})
        self.assertEqual(status, 400)
        self.assertIn("out of range", json.loads(body)["error"])
        status, _, _ = self.post("/api/info", {"data": self.enc(b"garbage")})
        self.assertEqual(status, 400)
        self.assertEqual(self.post("/api/nope", {})[0], 404)


if __name__ == "__main__":
    unittest.main()
