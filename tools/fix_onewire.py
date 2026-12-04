from pathlib import Path
import re

Import("env")

source = Path(env.subst("$PROJECT_LIBDEPS_DIR/$PIOENV/OneWire/OneWire.cpp"))
if source.is_file():
    original = source.read_bytes()
    # #undef takes only the macro name, even for function-like macros.
    fixed = re.sub(
        rb"^(#[ \t]*undef[ \t]+(?:noInterrupts|interrupts))\(\)[^\r\n]*",
        rb"\1",
        original,
        flags=re.MULTILINE,
    )
    if fixed != original:
        source.write_bytes(fixed)
