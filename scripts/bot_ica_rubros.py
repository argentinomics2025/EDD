"""EC-021 — ICA rubros legacy importer RETIRED.

The previous script embedded February 2026 in the source, parsed unrelated
XLS editions by fixed columns and performed destructive DELETE+INSERT against
three production tables (datos_comex, comex_rubros, socios_comerciales), using
a shared privileged Supabase credential. Git history preserves the original.

Use only an edition-aware, append-only, independently validated replacement.
"""

def run() -> None:
    raise RuntimeError(
        "EC021_ICA_RUBROS_LEGACY_DISABLED: fuente, edición y escritor exclusivo "
        "no certificados. Prohibidos DELETE+INSERT y escrituras compartidas."
    )


if __name__ == "__main__":
    run()
