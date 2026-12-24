"""Pre-commit check: everything in `deploy/secrets/` is encrypted, down to the last value."""

import re
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Final

import yaml

from hub_tools.staging_secrets import is_fully_encrypted

SUFFIX: Final = ".enc.yaml"
# sops encrypts comments too (`#ENC[...]`); a readable one was added by hand.
READABLE_COMMENT: Final = re.compile(r"#(?!ENC\[)")


def _repeats_a_key(node: yaml.Node | None) -> bool:
    """A parser keeps the last of two equal keys, so the first would escape the check."""
    if isinstance(node, yaml.SequenceNode):
        return any(_repeats_a_key(item) for item in node.value)
    if not isinstance(node, yaml.MappingNode):
        return False
    names = [key.value for key, _ in node.value]
    return len(names) != len(set(names)) or any(_repeats_a_key(value) for _, value in node.value)


def problem(path: Path) -> str | None:
    """Why `path` must not be committed, or None. Never quotes the file."""
    if not path.name.endswith(SUFFIX):
        return f"only *{SUFFIX} files belong here"
    try:
        text = path.read_text(encoding="utf-8")
        node, document = yaml.compose(text), yaml.safe_load(text)
    except OSError, UnicodeDecodeError, yaml.YAMLError:
        return "cannot be read as one YAML document"
    if READABLE_COMMENT.search(text):
        return "has a readable comment"
    if _repeats_a_key(node):
        return "has the same key twice"
    if not isinstance(document, dict) or not is_fully_encrypted(document):
        return "has values that are not encrypted"
    return None


def main(argv: Sequence[str]) -> int:
    found = {name: reason for name in argv if (reason := problem(Path(name)))}
    for name, reason in found.items():
        sys.stderr.write(f"{name}: {reason}\n")
    if found:
        sys.stderr.write("Create it with `make staging-secrets`; never commit clear text.\n")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
