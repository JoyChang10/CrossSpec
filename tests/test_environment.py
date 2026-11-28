from importlib import import_module


def test_initial_dependencies_import():
    for module_name in (
        "pymupdf",
        "pdfplumber",
        "pandas",
        "pydantic",
        "duckdb",
        "pytest",
        "openpyxl",
        "requests",
    ):
        import_module(module_name)
