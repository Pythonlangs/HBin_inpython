**i found an way to communicate with other languages using HBin±, and a possible security bug! Fixing it.**
this is made by `Claude`, it didn't find bugs. hard language trust
# HBin

HBin is a tiny esoteric language that you write in **hex digits**. It comes in two versions, plus a small editor window:

| File | What it is |
|---|---|
| `hbin_plus.py` | **HBin+**: every operation is 2 bytes (4 hex digits), 16 registers, bittypes (16/64-bit, signed/unsigned) |
| `hbin_old.py` | **HBin-**: the original version, 1 hex digit per command, 2 registers |
| `hbin_studio.py` | **HBin Studio**: a small editor window with a Run button for both versions (desktop and phone layout) |

HBin is an **interpreter** written in Python: it reads the hex text and runs it directly. Nothing is compiled. It needs Python 3 (tested on 3.12) and no extra packages (the editor window uses `tkinter`).

> HBin is a hobby language. It is made for fun and puzzles, not for real work. See [Limitations](#limitations).

## Quick start

```
python3 hbin_plus.py
```

Type a program, then press Enter on an **empty line** to run it:

```
> (empty line to run)
1048 7001 1069 7001

Hi
```

How it works: `1048` sets register 0 to `48` (the letter H), and `7001` prints register 0 as a character. Then the same for `69` (the letter i).

Type `help` for the full command list, `debug` to switch debug text on or off, and `quit` to leave.

Run a file with `r` and its **full path** (only `.hbin` files):

```
r /Users/you/hbin/examples/plus/hi.hbin
```
**(this only works in the raw hbin files)**

Save what you type after a `w` line:

```
w /Users/you/hi.hbin
1048 7001 1069 7001
```
**(that no longer works)**

## HBin+ in a nutshell

Every operation is **2 bytes = 4 hex digits**: `[opcode][operand]`.

```
1a ff
|  |
|  +-- operand byte (00-ff)
+----- opcode byte: first digit = what to do, second digit = register (0-f)
```

So `1aff` means "set register a (10) to ff (255)".

There are 16 registers, named by one hex digit (`0`-`f`). They all start at 0. Below, `r` is a register, `nn` is a byte (`00`-`ff`), and `s` is another register.

| Operation | Meaning |
|---|---|
| `1r nn` | r = nn |
| `2r nn` `3r nn` `4r nn` `5r nn` | r += nn, r -= nn, r *= nn, r //= nn |
| `6r nn` | r = r×256 + nn (builds big numbers: `1aff 6aff` gives 65535) |
| `7r 00` / `7r 01` / `7r 02` | print r as a number / as a character / print a new line |
| `8r 0s` | r = s |
| `9r 0s` `ar 0s` `br 0s` `cr 0s` | r += s, r -= s, r *= s, r //= s |
| `00 00` | stop |
| `01 nn` | loop: repeat the lines below nn times (`00` skips the loop) |
| `02 00` | end of loop |
| `03 00` | else |
| `04 00` | end of if |
| `05 xy` | swap registers x and y |
| `dr nn` | wait `nn` tenths of a second; if `nn` is `00`, wait as long as the number in register r says |

### Waiting

`dr nn` pauses the program. One unit is a tenth of a second, so `d00a` waits 1 second. With `nn` = `00` it reads the time from register r instead, which lets you wait for longer than 25.5 seconds: `1000 d000` waits `0` units, but `10ff 60ff d000` waits 65535 units (more than 1.8 hours). In `bittype = int`, a negative number in the register is an error. Press **Ctrl+C** in the console (or the **Stop** button in HBin Studio) to stop a waiting program.

```
-- counts 1 to 5, half a second apart
1000
0105
2001
7000
7002
d005
0200
```

To change what one unit means, edit `WAIT_UNIT` (in seconds) near the top of the interpreter file.

### If / elif / else

`f c r x` is an **if** and `e c r x` is an **elif**. Both take 4 digits: tag, condition, register tested, and what it is compared with.

| `c` | Condition |
|---|---|
| `0` `1` `2` `3` `4` `5` | `r == x`, `!=`, `>`, `<`, `>=`, `<=` (x is a number 0-f) |
| `6` `7` `8` `9` `a` `b` | the same six comparisons, but x is a **register** |

Every if needs a `04 00` at its end; `03 00` (else) is optional.

```
-- prints Y if register 0 is 5, otherwise N
1005
f005
1159 7101
0300
114e 7101
0400
```

### Bittypes

A `bittype` line applies to every line below it:

```
bittype = normal      16-bit numbers (default)
bittype = expanded    64-bit numbers
bittype = uint        unsigned numbers (default)
bittype = int         signed numbers (negatives allowed, division rounds toward 0)
```

`expanded` ends at a later `normal`, and `int` ends at a later `uint`. Registers wrap around at the limits.

### Memory

HBin has one memory, kept in the file `memhbin.mbin` next to the script. It is plain text with **one hex number per line**, so other programs (C, C++, Python...) can write text or colors into it.

| Command | Meaning |
|---|---|
| `m0` | read the next number from memory into register 0 (past the end gives 0) |
| `m1` | write register 0 to memory (the first `m1` of a run starts the memory fresh) |
| `m2` | stop writing (the next `m1` starts a fresh memory again) |
| `m3` | memory test: writes and reads 16 values, shows the results, keeps your memory |

`m` is not a hex digit, so it is written with its digit (`m1`) between operations:

```
1048 m1 1069 m1 m2
m0 7001 m0 7001
```

Writing text into memory from Python:

```python
with open("memhbin.mbin", "w") as f:
    for ch in "Hi":
        f.write(f"{ord(ch):X}\n")
    f.write("0\n")
```

### Comments, spaces, debug

- A line starting with `--` is a comment (comments only work on their own line).
- Spaces are ignored. A run of hex digits must hold whole operations (a multiple of 4 digits).
- Put `-DEBUG-` on a line above your program (or above an `r` line) to show debug text for that run. Inside a `.hbin` file it does nothing.
- Errors show the line number in **hex** (for example `line 00f4` is line 244).

## HBin- in a nutshell

One hex digit per command, two registers (A and B), 16-bit by default. A command marked `x` takes the next digit as its argument.

| Command | Meaning |
|---|---|
| `0` | A = 0 |
| `1 x` `2 x` `3 x` `4 x` `5 x` | A = x, A += x, A -= x, A *= x, A //= x |
| `6 x` | A = A×16 + x |
| `7` / `8` | print A as a number / as a character |
| `9` | A += B |
| `A` / `B` | B = A / A = B |
| `C` | swap A and B |
| `D x` ... `E` | repeat x times (up to 15) |
| `F0` | stop |
| `F1 c x` ... `F2 c x` ... `F3` ... `F4` | if / elif / else / end of if |
| `M0` `M1` `M2` `M3` | memory: read into A, write A, stop writing, test |
| `W1` - `WF` / `W0` | wait 1 to 15 tenths of a second / wait as long as A says |

Conditions `c`: `0` `1` `2` `3` `4` `5` compare A with the digit x (`==`, `!=`, `>`, `<`, `>=`, `<=`); `6`-`b` compare A with B (x is ignored, write `0`). `M` and `W` are not hex digits; they are always followed by a digit (`M1`, `W5`). A first line `bittype = expanded` makes the numbers 64-bit. (A line that starts with `w` followed by a path is the save command, but `W 5` is a wait.)

```
-- prints Hi and a new line
14 68 8 16 69 8 1A 8
```

## Examples

The `examples/` folder has programs for both versions (`plus/` and `minus/`). A file written for one version will give errors in the other.

## HBin Studio

```
python3 hbin_studio.py
```

A window with an editor (line numbers in hex, to match the errors), a Run and a **Stop** button, a version picker, built-in examples, Open/Save, a Debug switch, and a Help window. Output appears **while the program runs**, so a program with waits shows each line as it is printed. A line with an error is highlighted. Control characters in the output are shown as symbols, so a NUL character appears as `␀` (as `<00>` on the phone layout).

Keyboard shortcuts: Cmd/Ctrl+Return runs, Cmd/Ctrl+O opens, Cmd/Ctrl+S saves.

If `tkinter` is missing: python.org installers include it; with Homebrew, run `brew install python-tk`.

### On a phone (Pydroid 3)

HBin Studio has a compact layout for small screens: smaller buttons, full-width pickers, wider scroll bars, and a **hex keypad** (0-f, `m`, `w`, `--`, Space, Enter, Del) so you don't have to switch the phone keyboard between letters and numbers. The **Keys** button hides or shows the keypad.

- Keep `hbin_plus.py`, `hbin_old.py` and `hbin_studio.py` in the same folder and run `hbin_studio.py` in Pydroid 3 (it includes `tkinter`).
- The compact layout turns on by itself on Android or on a narrow screen. To choose it yourself: `python3 hbin_studio.py --mobile` or `--desktop` (or set the environment variable `HBIN_MOBILE` to `1` or `0`).
- You can also run `hbin_plus.py` or `hbin_old.py` directly: type the program in Pydroid's console, then press Enter on an empty line.

## Limitations

- Loops repeat a **fixed number of times** (up to 255 in HBin+, 15 in HBin-). There is no "loop until", no jump and no functions, so every program finishes. That also means HBin is not Turing complete. As a safety net a run stops after 10,000,000 operations.
- A wait has a resolution of a tenth of a second, and a run can only be stopped with Ctrl+C or the Stop button.
- Memory is a **stream**: you read forward and write by appending. There are no addresses.
- No keyboard input.
- In HBin+, an if can only compare with a number from 0 to f; for a bigger number, put it in a spare register and compare registers.
- You write raw hex by hand, so long programs are slow to write and easy to get wrong.

## Project layout

```
hbin_plus.py       HBin+ interpreter (and its prompt)
hbin_old.py        HBin- interpreter (and its prompt)
hbin_studio.py     editor window (needs both interpreters next to it)
examples/plus/     example programs for HBin+ (hi, count, wait, ifelse, signed, memory, loop65536)
examples/minus/    example programs for HBin- (hi, count, wait, ifelse, memory)
tests/             unit tests for both interpreters
```

## Tests

```
python3 -m unittest discover -s tests -v
```

The tests use a temporary memory file, so they never touch your real `memhbin.mbin`.

## License

No license, `copying, editing, and making this repo better, or worse is allowed.`
