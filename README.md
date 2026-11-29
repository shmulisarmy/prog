# pineapple

A small statically typed language with generic functions, generic classes and a bytecode VM, written in Python.

## Install

```sh
brew install shmulisarmy/pineapple/pineapple
```

Homebrew installs its own Python, so you don't need to set anything else up.

From source, with Python 3.14 or newer:

```sh
pip install .
```

## Usage

```sh
pineapple hello.code          # compile and run a program
pineapple --dump hello.code   # also print the compiled bytecode
pineapple                     # runs ./main.code
```

A program looks like this:

```
void void

global_int int = 10

main function[void] = function() void {
    a int = global_int + 5
    :printEntireStack
    return void
}
```

There are more examples in [golden/](golden/).

## Development

```sh
python -m unittest        # all tests, including the golden-output programs
python main.py --dump     # run ./main.code and show its bytecode
```
