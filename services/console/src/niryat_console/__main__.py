"""``niryat-console`` starts Streamlit. Extra arguments go to Streamlit, for example ``--server.port 8501``."""

import sys
from pathlib import Path


def main() -> None:
    from streamlit.web import cli

    app = Path(__file__).with_name("app.py")
    defaults = [
        "--browser.gatherUsageStats=false",
        "--client.toolbarMode=minimal",
        "--theme.primaryColor=#0b6b57",
        "--theme.base=light",
    ]
    sys.argv = ["streamlit", "run", str(app), *defaults, *sys.argv[1:]]
    sys.exit(cli.main())


if __name__ == "__main__":
    main()
