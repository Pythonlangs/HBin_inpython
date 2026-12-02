import os
import time

HELP = """
HBin+  |  every operation is 2 bytes = 4 hex digits:  [opcode][operand]

   1a ff
   |  |
   |  +-- operand byte (a number 00-ff)
   +----- opcode byte: first digit = what to do, second digit = register (0-f)

   so  1a ff  means "set register A (10) to ff (255)"

Registers: 16 of them, named by one hex digit: 0 1 2 3 4 5 6 7 8 9 a b c d e f
(a = 10, b = 11 ... f = 15). All start at 0.   nn = any byte 00-ff.   r = a register.

  1r nn   r = nn                   7r 00   print r as a number
  2r nn   r += nn                  7r 01   print r as a character
  3r nn   r -= nn                  7r 02   print a new line (r is ignored)
  4r nn   r *= nn                  8r 0s   r = s          (s = a register, written 00-0f)
  5r nn   r //= nn                 9r 0s   r += s
  6r nn   r = r*256 + nn           ar 0s   r -= s
          (builds big numbers)     br 0s   r *= s
                                   cr 0s   r //= s

  00 00   stop the program         03 00   else
  01 nn   loop: repeat nn times    04 00   end of if
  02 00   end of loop              05 xy   swap registers x and y
  dr nn   wait nn tenths of a second (nn = 00: wait as long as the number in register r says)
          Press Ctrl+C (or the Stop button in HBin Studio) to stop a program that is waiting.

If / elif (4 digits, one per part):   f c r x   if      e c r x   elif
  c = the condition, r = the register that is tested, x = what it is compared with

  c = 0: r == x   1: r != x   2: r > x   3: r < x   4: r >= x   5: r <= x
      (x is a number from 0 to f)
  c = 6: r == register x   7: !=   8: >   9: <   a: >=   b: <=
      (x is a register: f678 means "if register 7 == register 8")

  elif is only checked if nothing above it was true. Every if needs a 04 00 at its end.
  03 00 (else) is optional. To compare with a number above f, put it in a spare
  register first (1c64) and use c = 6-b.

Bittypes (a line on its own; applies to every line below it):
  bittype = normal      16-bit numbers (the default)
  bittype = expanded    64-bit numbers
  bittype = uint        unsigned numbers, 0 and up (the default)
  bittype = int         signed numbers: negatives are allowed, divide rounds toward 0
  expanded ends at a later "normal", and int ends at a later "uint".
  Registers wrap around when they go past the limits.

Memory (one memory for everything, kept in the file memhbin.mbin next to this script):
  m0   read the next number from memory into register 0
  m1   write register 0 to memory (the first m1 of a run starts the memory fresh)
  m2   stop writing (the next m1 starts a fresh memory again)
  m3   memory test: writes and reads 16 values, shows the results, keeps your memory
  "m" is not hex, so it is written with its digit (m1) between operations on a line:
      1048 m1 1069 m1 m2   then   m0 7001 m0 7001   prints Hi
  The file is plain text, one hex number per line (48 is H), so other programs
  (C, C++, Python...) can write text or colors into it for HBin+ to read.
  Reading past the end gives 0, so text works well with a 0 at the end.

Debug: put  -DEBUG-  on a line above your program (or above an r line) to show the
  DEBUG lines for that run. Debug text always starts on a new line.
  Inside a .hbin file -DEBUG- does nothing.
  Type  debug  on its own to turn the DEBUG lines on or off for every run.

Lines:
  Spaces are ignored. Every run of hex digits must hold whole operations (a multiple of 4 digits).
  Comments: a line that starts with --  is ignored.
  Finish typing a program with an empty line.
  Errors show the line number in hex (example: line 00f4).

Files (type the command on the first line, then press Enter twice):
  r <full path>   run a .hbin file,   e.g.  r /Users/you/hi.hbin
  w <full path>   save the lines you type after it as a .hbin file
                  e.g.  w /Users/you/hi.hbin
                        1048 7001 1069 7001
                  (a blank line ends the typing, so no blank lines inside)

Examples:
  -- prints Hi
  1048 7001 1069 7001

  -- counts 1 to 9, one per line
  1000
  0109
  2001
  7000
  7002
  0200

  -- prints Y if register 0 is 5, otherwise N
  1005
  f005
  1159 7101
  0300
  114e 7101
  0400
"""

WIDTHS = {"normal": 16, "expanded": 64}
SIGNS = {"uint": False, "int": True}
HEX = "0123456789ABCDEF"
MAX_STEPS = 10_000_000

MEMORY_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "memhbin.mbin")
DEBUG = False       # on for one run with a -DEBUG- line, or for every run with the debug command
HEXDIGITS = "0123456789abcdefABCDEF"


AT_LINE_START = True    # is the cursor at the start of a line? (so debug text can start on a new line)


def show(text: str) -> None:
    """Program output: no newline is added, but we remember where the cursor is."""
    global AT_LINE_START
    print(text, end="", flush=True)
    if text:
        AT_LINE_START = text.endswith("\n")


def say(text: str = "") -> None:
    """A whole line of text."""
    global AT_LINE_START
    print(text)
    AT_LINE_START = True


def debug_line(text: str) -> None:
    """Debug text always starts on a new line."""
    if not AT_LINE_START:
        say()
    say(text)


class Memory:
    """The one memory: the file memhbin.mbin, one hex number per line, any length."""

    def __init__(self, path=None, quiet=False):
        self.path = path or MEMORY_FILE
        self.quiet = quiet
        self.values = None      # loaded the first time memory is used
        self.cursor = 0         # which number m0 reads next
        self.writing = False

    def note(self, text: str) -> None:
        if DEBUG and not self.quiet:
            debug_line(f"[memory] {text}")

    def load(self) -> None:
        self.values = []
        if not os.path.exists(self.path):
            return
        try:
            with open(self.path, "r", encoding="utf-8-sig") as f:
                text = f.read()
        except OSError as e:
            raise HBinError(f'could not read the memory file "{self.path}": {e.strerror}.')
        except UnicodeDecodeError:
            raise HBinError(f'the memory file "{self.path}" is not a plain text file.')
        for n, raw in enumerate(text.splitlines(), 1):
            s = raw.strip()
            if s == "" or s.startswith("--"):
                continue
            if not all(c in HEXDIGITS for c in s):
                raise HBinError(
                    f'the memory file has "{s}" on line {ln(n)}, which is not a hex number '
                    f"(one hex number per line)."
                )
            self.values.append(int(s, 16))

    def put(self, mode: str, text: str) -> None:
        try:
            with open(self.path, mode, encoding="utf-8") as f:
                f.write(text)
        except OSError as e:
            raise HBinError(f'could not write the memory file "{self.path}": {e.strerror}.')

    def read(self) -> int:
        """m0: the next number in memory (0 once it has run out)."""
        if self.values is None:
            self.load()
        if self.cursor < len(self.values):
            v = self.values[self.cursor]
            self.cursor += 1
            self.note(f"m0 read {v:X}")
        else:
            v = 0
            self.note("m0 read past the end, got 0")
        return v

    def write(self, v: int) -> None:
        """m1: add a number to memory. The first m1 of a run starts the memory fresh."""
        if not self.writing:
            self.values = []
            self.cursor = 0
            self.writing = True
            self.put("w", "")
            self.note("m1 started a fresh memory")
        self.put("a", f"{v:X}\n")
        self.values.append(v)
        self.note(f"m1 wrote {v:X}")

    def stop(self) -> None:
        """m2: stop writing (the next m1 starts a fresh memory again)."""
        self.writing = False
        self.note("m2 stopped writing")

    def test(self) -> None:
        """m3: write and read 16 values, show the results, then put your memory back."""
        say()
        say(f"memory test ({os.path.basename(self.path)}): write and read 16 times")
        backup = None
        if os.path.exists(self.path):
            try:
                with open(self.path, "rb") as f:
                    backup = f.read()
            except OSError as e:
                raise HBinError(f'could not read the memory file "{self.path}": {e.strerror}.')
        passed, on_disk = 0, False
        try:
            probe = Memory(self.path, quiet=True)
            expected = [i * 0x11 for i in range(16)]
            for i, want in enumerate(expected, 1):
                probe.write(want)
                got = probe.read()
                passed += got == want
                say(f"  {i:2}/16  wrote {want:02X}  read {got:02X}  {'ok' if got == want else 'FAILED'}")
            check = Memory(self.path, quiet=True)
            check.load()
            on_disk = check.values == expected
            say(f"  file check: {'all 16 values are in the file' if on_disk else 'FAILED, the file does not match'}")
        finally:
            try:
                if backup is None:
                    if os.path.exists(self.path):
                        os.remove(self.path)
                else:
                    with open(self.path, "wb") as f:
                        f.write(backup)
            except OSError as e:
                raise HBinError(f'could not put the memory file back: {e.strerror}.')
        say(f"memory test: {'PASSED' if passed == 16 and on_disk else 'FAILED'} ({passed}/16). Your memory was put back.")

class Op:
    """One decoded operation."""

    def __init__(self, kind, reg, val, cond, mode, line, text):
        self.kind = kind    # what to do, like "SET" or "IF"
        self.reg = reg      # the register it works on
        self.val = val      # a number, or a second register
        self.cond = cond    # the condition (only for IF / ELIF)
        self.mode = mode    # (bits, signed) of the line it is on
        self.line = line
        self.text = text


CONTROL = {0: "STOP", 1: "LOOP", 2: "ENDLOOP", 3: "ELSE", 4: "ENDIF", 5: "SWAP"}
WITH_NUMBER = {1: "SET", 2: "ADD", 3: "SUB", 4: "MUL", 5: "DIV", 6: "APPEND"}
WITH_REGISTER = {8: "COPY", 9: "ADDR", 0xA: "SUBR", 0xB: "MULR", 0xC: "DIVR"}
NAMES = "0123456789abcdef"


class HBinError(Exception):
    """Holds one or more error messages."""

    def __init__(self, messages):
        if isinstance(messages, str):
            messages = [messages]
        self.messages = messages
        super().__init__("; ".join(messages))


class HBinStopped(HBinError):
    """The run was stopped from outside (the Stop button in HBin Studio)."""


WAIT_UNIT = 0.1         # seconds per wait unit (tenths of a second)
STOP_REQUESTED = False


def request_stop() -> None:
    """Ask a running program to stop (used by the Stop button in HBin Studio)."""
    global STOP_REQUESTED
    STOP_REQUESTED = True


def wait(units: int) -> None:
    """Wait units * WAIT_UNIT seconds, while watching for a stop request."""
    if DEBUG:
        debug_line(f"[wait] {units} x {WAIT_UNIT} s")
    end = time.monotonic() + units * WAIT_UNIT
    while True:
        if STOP_REQUESTED:
            raise HBinStopped("the run was stopped.")
        left = end - time.monotonic()
        if left <= 0:
            return
        time.sleep(min(left, 0.05))


def ln(n: int) -> str:
    """Line number as 4-digit hex, e.g. 244 -> 00f4."""
    return f"{n:04x}"


def conv(v: int, mode) -> int:
    """Wrap a number into the range of the current bittype."""
    bits, signed = mode
    v &= (1 << bits) - 1
    if signed and v >= 1 << (bits - 1):
        v -= 1 << bits
    return v


def compare(c: int, left: int, right: int) -> bool:
    if c == 0: return left == right
    if c == 1: return left != right
    if c == 2: return left > right
    if c == 3: return left < right
    if c == 4: return left >= right
    return left <= right


def opener(op) -> str:
    if op.kind == "LOOP":
        return f'the loop "{op.text}" from line {ln(op.line)} (needs "02 00")'
    return f'the if "{op.text}" from line {ln(op.line)} (needs "04 00")'


def decode(text: str, mode, line: int) -> Op:
    """Turn 4 hex digits into one operation."""
    opcode, nn = int(text[:2], 16), int(text[2:], 16)
    hi, lo = opcode >> 4, opcode & 0xF
    shown = f"{text[:2].lower()} {text[2:].lower()}"

    def fail(msg):
        raise HBinError(f'at line {ln(line)}, operation "{shown}": {msg}')

    if hi == 0:
        if lo not in CONTROL:
            fail(f'"0{lo:x}" is not a command (the 0 commands are 00 to 05).')
        if lo not in (1, 5) and nn != 0:
            fail("the second byte must be 00 for this command.")
        if lo == 5:                                     # swap: both registers are in the second byte
            return Op("SWAP", nn >> 4, nn & 0xF, 0, mode, line, shown)
        return Op(CONTROL[lo], 0, nn, 0, mode, line, shown)

    if hi in (0xE, 0xF):                                # f = if, e = elif:  [f][c] [r][x]
        if lo > 0xB:
            fail(f'the condition "{lo:x}" is not valid (it goes from 0 to b).')
        kind = "IF" if hi == 0xF else "ELIF"
        return Op(kind, nn >> 4, nn & 0xF, lo, mode, line, shown)

    if hi == 0xD:                                       # d = wait
        return Op("WAIT", lo, nn, 0, mode, line, shown)

    if hi in WITH_NUMBER:
        return Op(WITH_NUMBER[hi], lo, nn, 0, mode, line, shown)
    if hi == 7:
        if nn > 2:
            fail("the second byte must be 00 (print number), 01 (print character) or 02 (new line).")
        return Op("PRINT", lo, nn, 0, mode, line, shown)
    if nn > 0xF:
        fail("the second byte must be 00 to 0f (the other register).")
    return Op(WITH_REGISTER[hi], lo, nn, 0, mode, line, shown)


def decode_run(digits, mode, n):
    """Turn a run of hex digits into operations. Returns (operations, problems)."""
    found, problems = [], []
    if len(digits) % 4:
        problems.append(
            f"at line {ln(n)}, {len(digits)} hex digits were found in a row, but every operation is "
            f"4 digits (2 bytes), so they must come in multiples of 4."
        )
        return found, problems
    for i in range(0, len(digits), 4):
        try:
            found.append(decode("".join(digits[i:i + 4]), mode, n))
        except HBinError as e:
            problems.extend(e.messages)
    return found, problems


def parse(source: str):
    bits, signed = 16, False
    ops, errors = [], []

    for n, raw in enumerate(source.splitlines(), 1):
        s = raw.strip()
        if s == "" or s.startswith("--") or s.lower() == "-debug-":               # blank line or comment
            continue

        compact = s.replace(" ", "").lower()
        if compact.startswith("bittype"):
            value = compact[len("bittype="):] if compact.startswith("bittype=") else ""
            if value in WIDTHS:
                bits = WIDTHS[value]
            elif value in SIGNS:
                signed = SIGNS[value]
            else:
                errors.append(
                    f'at line {ln(n)}, unknown bittype setting "{s}" '
                    f"(use normal, expanded, uint or int)."
                )
            continue

        mode = (bits, signed)
        text = "".join(s.split())
        digits, bad, problems, line_ops = [], [], [], []
        i = 0
        while i < len(text):
            ch = text[i]
            if ch in "mM":                              # memory command: m + one digit
                found, probs = decode_run(digits, mode, n)
                line_ops += found
                problems += probs
                digits = []
                nxt = text[i + 1] if i + 1 < len(text) else ""
                if nxt in ("0", "1", "2", "3"):
                    line_ops.append(Op("MEM", 0, int(nxt), 0, mode, n, f"m{nxt}"))
                    i += 2
                else:
                    problems.append(
                        f'at line {ln(n)}, "m" needs a digit from 0 to 3 right after it '
                        f"(m0 read, m1 write, m2 stop writing, m3 memory test)."
                    )
                    i += 2 if nxt != "" and nxt.upper() in HEX else 1   # skip the wrong digit too
            elif ch.upper() in HEX:
                digits.append(ch.upper())
                i += 1
            else:
                bad.append(ch)
                i += 1
        found, probs = decode_run(digits, mode, n)
        line_ops += found
        problems += probs

        if bad:
            shown = " + ".join(f'"{c}"' for c in bad)
            if len(bad) == 1:
                errors.append(f"at line {ln(n)}, a non-hex character {shown} was found.")
            else:
                errors.append(f"at line {ln(n)}, non-hex characters {shown} were found.")
        else:
            errors.extend(problems)
            ops.extend(line_ops)

    if errors:
        raise HBinError(errors)
    return ops


def match_blocks(ops):
    partner, nxt, endof, stack = {}, {}, {}, []

    for idx, op in enumerate(ops):
        k = op.kind
        if k == "LOOP":
            stack.append({"kind": "LOOP", "idx": idx, "op": op})

        elif k == "IF":
            stack.append({"kind": "IF", "op": op, "branches": [idx], "else": False})

        elif k in ("ELIF", "ELSE"):
            if not stack:
                raise HBinError(f'at line {ln(op.line)}, "{op.text}" has no matching if before it.')
            top = stack[-1]
            if top["kind"] != "IF":
                raise HBinError(
                    f'at line {ln(op.line)}, "{op.text}" found, but the innermost open block is {opener(top["op"])}.'
                )
            if top["else"]:
                raise HBinError(f'at line {ln(op.line)}, "{op.text}" cannot come after an else ("03 00") in the same if.')
            top["branches"].append(idx)
            if k == "ELSE":
                top["else"] = True

        elif k == "ENDIF":
            if not stack:
                raise HBinError(f'at line {ln(op.line)}, "04 00" has no matching if before it.')
            top = stack[-1]
            if top["kind"] != "IF":
                raise HBinError(
                    f'at line {ln(op.line)}, "04 00" found, but the innermost open block is {opener(top["op"])}.'
                )
            branches = top["branches"]
            for j, br in enumerate(branches):
                nxt[br] = branches[j + 1] if j + 1 < len(branches) else idx
                endof[br] = idx
            stack.pop()

        elif k == "ENDLOOP":
            if not stack:
                raise HBinError(f'at line {ln(op.line)}, "02 00" has no matching loop ("01 nn") before it.')
            top = stack[-1]
            if top["kind"] != "LOOP":
                raise HBinError(
                    f'at line {ln(op.line)}, "02 00" found, but the innermost open block is {opener(top["op"])}.'
                )
            partner[top["idx"]] = idx
            partner[idx] = top["idx"]
            stack.pop()

    if stack:
        raise HBinError([f"at line {ln(b['op'].line)}, {opener(b['op'])} was never closed." for b in stack])
    return partner, nxt, endof


def divide(v: int, d: int) -> int:
    """Whole-number division that rounds toward 0, whatever the signs are."""
    q = abs(v) // abs(d)
    return -q if (v < 0) != (d < 0) else q


def run(source: str) -> None:
    global STOP_REQUESTED
    STOP_REQUESTED = False
    ops = parse(source)
    partner, nxt, endof = match_blocks(ops)

    regs = [0] * 16
    mem = Memory()
    cur = (16, False)   # the bittype the registers are currently held in
    pc = steps = 0
    loops = []          # [start_index, remaining]
    arrived = False     # True if we got to this operation by jumping from a false branch

    while pc < len(ops):
        steps += 1
        if STOP_REQUESTED:
            raise HBinStopped("the run was stopped.")
        op = ops[pc]
        came_by_jump = arrived
        arrived = False

        if steps > MAX_STEPS:
            raise HBinError(
                f"at line {ln(op.line)}, too many steps ({MAX_STEPS:,}); "
                f"the program was stopped (infinite loop?)."
            )

        m, k, r = op.mode, op.kind, op.reg
        if m != cur:                                    # the bittype changed: read every register in it
            regs[:] = [conv(v, m) for v in regs]
            cur = m

        if k == "SET": regs[r] = conv(op.val, m)
        elif k == "ADD": regs[r] = conv(regs[r] + op.val, m)
        elif k == "SUB": regs[r] = conv(regs[r] - op.val, m)
        elif k == "MUL": regs[r] = conv(regs[r] * op.val, m)
        elif k == "DIV":
            if op.val == 0:
                raise HBinError(
                    f'at line {ln(op.line)}, operation "{op.text}" tried to divide register '
                    f"{NAMES[r]} ({regs[r]}) by 0."
                )
            regs[r] = conv(divide(regs[r], op.val), m)
        elif k == "APPEND": regs[r] = conv(regs[r] * 256 + op.val, m)
        elif k == "PRINT":
            v = regs[r]
            if op.val == 0:
                show(str(v))
            elif op.val == 1:
                ok = 0 <= v < 0x110000 and not 0xD800 <= v <= 0xDFFF
                show(chr(v) if ok else "?")
            else:
                show("\n")
        elif k == "COPY": regs[r] = regs[op.val]
        elif k == "ADDR": regs[r] = conv(regs[r] + regs[op.val], m)
        elif k == "SUBR": regs[r] = conv(regs[r] - regs[op.val], m)
        elif k == "MULR": regs[r] = conv(regs[r] * regs[op.val], m)
        elif k == "DIVR":
            if regs[op.val] == 0:
                raise HBinError(
                    f'at line {ln(op.line)}, operation "{op.text}" tried to divide register '
                    f"{NAMES[r]} ({regs[r]}) by register {NAMES[op.val]}, which is 0."
                )
            regs[r] = conv(divide(regs[r], regs[op.val]), m)
        elif k == "SWAP": regs[r], regs[op.val] = regs[op.val], regs[r]
        elif k == "WAIT":
            units = op.val if op.val != 0 else regs[r]
            if units < 0:
                raise HBinError(
                    f'at line {ln(op.line)}, operation "{op.text}": register {NAMES[r]} holds {units}, '
                    f"and a program can't wait a negative time."
                )
            wait(units)
        elif k == "MEM":
            try:
                if op.val == 0: regs[0] = conv(mem.read(), m)
                elif op.val == 1: mem.write(regs[0] & ((1 << m[0]) - 1))
                elif op.val == 2: mem.stop()
                else: mem.test()
            except HBinError as e:
                raise HBinError([f'at line {ln(op.line)}, operation "{op.text}": {msg}' for msg in e.messages])
        elif k == "LOOP":
            if op.val == 0:
                pc = partner[pc]            # skip the loop entirely
            else:
                loops.append([pc, op.val])
        elif k == "ENDLOOP":
            loops[-1][1] -= 1
            if loops[-1][1] > 0:
                pc = loops[-1][0]           # back to the loop start (the +1 below enters the body)
            else:
                loops.pop()
        elif k in ("IF", "ELIF"):
            c = op.cond
            right = op.val if c < 6 else regs[op.val]
            holds = compare(c % 6, regs[r], right)
            if k == "IF":
                if not holds:
                    pc = nxt[pc]
                    arrived = True
                    continue
            elif came_by_jump:
                if not holds:
                    pc = nxt[pc]
                    arrived = True
                    continue
            else:                           # a branch above already ran
                pc = endof[pc]
                continue
        elif k == "ELSE":
            if not came_by_jump:            # a branch above already ran
                pc = endof[pc]
                continue
        elif k == "STOP":
            break
        pc += 1
    say()


# ---------- Files ----------

def clean_path(raw: str) -> str:
    path = raw.strip().strip('"').strip("'")   # allow pasted "quoted" paths
    return path.replace("\\ ", " ")            # macOS Terminal escapes spaces as "\ "


def check_path(path: str, cmd: str) -> None:
    """Checks shared by r and w: full path and .hbin extension."""
    if not path:
        raise HBinError(f'"{cmd}" needs a full file path, example: {cmd} /Users/you/hi.hbin')
    if not os.path.isabs(path):
        raise HBinError(f'"{cmd}" needs the full path, but "{path}" is not one.')
    if not path.lower().endswith(".hbin"):
        raise HBinError(f'"{cmd}" only works with .hbin files, but "{os.path.basename(path)}" is not one.')


def read_file(raw_path: str) -> str:
    path = clean_path(raw_path)
    check_path(path, "r")
    if not os.path.exists(path):
        raise HBinError(f'file "{path}" was not found.')
    if not os.path.isfile(path):
        raise HBinError(f'"{path}" is a folder, not a file.')
    try:
        with open(path, "r", encoding="utf-8-sig") as f:   # utf-8-sig skips hidden BOM
            text = f.read()
    except OSError as e:
        raise HBinError(f'could not read "{path}": {e.strerror}.')
    except UnicodeDecodeError:
        raise HBinError(f'"{os.path.basename(path)}" is not a plain text file.')

    if text.lstrip().startswith("{\\rtf"):
        raise HBinError(
            f'"{os.path.basename(path)}" is a rich text (RTF) file, not plain text. '
            f"In TextEdit use Format > Make Plain Text (Shift+Cmd+T), then save it again."
        )
    return text


def write_file(raw_path: str, lines) -> None:
    path = clean_path(raw_path)
    check_path(path, "w")
    program = "\n".join(lines)
    if not program.strip():
        raise HBinError('nothing to save. Type the program on the lines after the "w" line.')
    if os.path.isdir(path):
        raise HBinError(f'"{path}" is a folder, not a file.')
    folder = os.path.dirname(path)
    if not os.path.isdir(folder):
        raise HBinError(f'the folder "{folder}" does not exist.')
    if os.path.exists(path):
        answer = input(f'"{path}" already exists. Overwrite? (y/n) ').strip().lower()
        if answer != "y":
            print("Not saved.")
            return
    try:
        with open(path, "w", encoding="utf-8") as f:
            f.write(program + "\n")
    except OSError as e:
        raise HBinError(f'could not write "{path}": {e.strerror}.')
    print(f'Saved {len(lines)} line(s) to "{path}".')


# ---------- Main ----------

def split_debug(lines):
    """Pull the -DEBUG- marker lines out of what was typed.
    Lines after a w command are kept exactly as typed (they are going into a file)."""
    kept, found, saving = [], False, False
    for line in lines:
        if line.strip().lower() == "-debug-" and not saving:
            found = True
            continue
        kept.append(line)
        if len(kept) == 1:
            low = line.strip().lower()
            saving = low == "w" or low.startswith("w ")
    return kept, found


def main() -> None:
    global DEBUG, AT_LINE_START
    print("HBin+  |  type 'help' or 'quit'")
    while True:
        print("\n> (empty line to run)")
        AT_LINE_START = True
        lines = []
        while True:
            line = input()
            if line == "":
                break
            lines.append(line)

        lines, marker = split_debug(lines)
        if not lines:
            if marker:
                print("-DEBUG- needs a program (or an r line) under it.")
            continue

        text = "\n".join(lines).strip().lower()
        if text == "quit":
            break
        if text == "help":
            print(HELP)
            continue
        if text == "debug":
            DEBUG = not DEBUG
            print(f"Debug is now {'ON' if DEBUG else 'OFF'}.")
            continue

        saved = DEBUG
        if marker:
            DEBUG = True
        try:
            first = lines[0].strip()
            low = first.lower()
            if low == "w" or low.startswith("w "):
                write_file(first[1:], lines[1:])
                continue
            if low == "r" or low.startswith("r "):
                source = read_file(first[1:])
            else:
                source = "\n".join(lines)
            if DEBUG:
                debug_line("DEBUG: " + repr(source))
            run(source)
        except KeyboardInterrupt:
            print("\nStopped.")
        except HBinError as e:
            print()
            for msg in e.messages:
                print(f"Error: {msg}")
        except Exception as e:
            print(f"\nError: {e}")
        finally:
            DEBUG = saved


if __name__ == "__main__":
    main()
