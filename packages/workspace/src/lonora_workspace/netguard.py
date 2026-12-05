"""compat-shim(after v0.3.0): the v1 compose files run `python -m lonora_workspace.netguard`;
the guard itself is lonora_computer.netguard (09 §10.3)."""

from lonora_computer.netguard import main

if __name__ == "__main__":
    main()
