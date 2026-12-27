from pathlib import Path
import sys

if not getattr(sys, "frozen", False):
    source_path = Path(__file__).resolve().parent / "src"
    if source_path.is_dir() and str(source_path) not in sys.path:
        sys.path.insert(0, str(source_path))


def main() -> int:
    try:
        from offline_assistant.entrypoint import main as application_main
    except ImportError as exc:
        print(
            "DexCode startup error\n"
            f"Required application dependency could not be loaded: {exc}\n"
            "From a source checkout, install DexCode with `python -m pip install .`.",
            file=sys.stderr,
        )
        return 1
    return application_main()


if __name__ == "__main__":
    raise SystemExit(main())
