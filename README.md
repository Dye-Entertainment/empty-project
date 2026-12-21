# pdfsm — PDF split & merge

A small tool to merge and split PDF files, with a simple browser interface and a command line.
Everything runs locally; files never leave your machine.

## Setup

Requires Python 3.9+ (only dependency: [pypdf](https://pypi.org/project/pypdf/)).

```sh
make install      # creates .venv and installs pdfsm into it
make test         # runs the test suite
make gui          # starts the browser interface
```

## Browser interface

`make gui` (or `.venv/bin/pdfsm gui`) starts a local server on http://127.0.0.1:8765/ and opens it.

- **Merge**: drop in PDFs, put them in order with ↑ ↓, optionally type which pages to take from
  each (empty = all), add the same file more than once with ⧉, then *Merge & download*.
- **Split**: drop in one PDF and choose one file per page, every N pages, or custom ranges
  separated by `;` (e.g. `1-3; 4-10; 11-`). The results download as a ZIP.

Options: `--port 0` picks a free port, `--no-browser` doesn't open a browser.

## Command line

```sh
pdfsm merge -o out.pdf a.pdf b.pdf:1-3 c.pdf:5-   # FILE[:PAGES], in order
pdfsm split book.pdf                               # one file per page
pdfsm split book.pdf --every 10 -d chapters/       # 10-page chunks
pdfsm split book.pdf --ranges 1-3 4-10 11-         # one file per range
pdfsm info book.pdf                                # page count
```

Existing files are never overwritten unless you pass `-f/--force`.

## Page syntax

1-based and inclusive, comma separated: `1-3,5,8-`

| spec   | meaning                     |
|--------|-----------------------------|
| `5`    | page 5                      |
| `2-4`  | pages 2, 3, 4               |
| `8-`   | page 8 to the end           |
| `-3`   | pages 1 to 3                |
| `end`  | the last page               |
| `4-1`  | pages 4, 3, 2, 1 (reversed) |
| empty / `all` | every page           |
