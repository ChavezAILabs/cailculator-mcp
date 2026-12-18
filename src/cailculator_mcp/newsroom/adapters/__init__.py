"""Source adapters: each turns one kind of source into Records with declared record types."""

ADAPTERS = {
    "local_file": {
        "status": "ready",
        "reads": "CSV, TSV, JSON or XLSX on this machine: state, county and city campaign-finance exports, "
                 "or any table. Declared schema; optional row filter, amendment rule (latest version per "
                 "filing kept) and split_by (one dataset per filer). Use preview_file first.",
        "needs": "a file path and a schema",
        "reconciliation": "run reconcile with the filer's published summary totals",
    },
    "fec_api": {
        "status": "ready",
        "reads": "Federal committees' itemized receipts (Schedule A) and report summaries from OpenFEC, "
                 "typed by record type, reconciled to the committee's reports, with joint-fundraising "
                 "look-through and links to filed pages.",
        "needs": "network access to api.open.fec.gov; FEC_API_KEY or ~/.fec_api_key (DEMO_KEY works, slowly)",
        "reconciliation": "automatic for Form 3 lines 11AI, 11B, 11C and 12 when the dates match report "
                          "boundaries; other forms and lines are typed by form and line and left unmapped",
        "notice": "52 U.S.C. 30111(a)(4): contributor information may not be sold or used to solicit "
                  "contributions or for commercial purposes. Names, city, state, employer and occupation "
                  "are kept; street address, phone and email never are, and ZIP is cut to 5 digits.",
    },
    "fec_bulk": {
        "status": "planned",
        "reads": "FEC bulk files, for whole peer sets without API rate limits.",
        "needs": "downloaded FEC bulk files",
    },
    "census_acs": {
        "status": "deferred (no use case yet)",
        "reads": "Census ACS estimates with margins of error.",
        "needs": "CENSUS_API_KEY",
    },
}

# Versions come from the adapters themselves, the same values stamped on every load's provenance:
# a number kept here fell behind (1.1.0 listed while local_file was 1.3.0 and fec_api 1.3.1).
from . import fec_api as _fec_api, local_file as _local_file  # noqa: E402

ADAPTERS["local_file"] = {"status": "ready", "version": _local_file.VERSION,
                          **{k: v for k, v in ADAPTERS["local_file"].items() if k != "status"}}
ADAPTERS["fec_api"] = {"status": "ready", "version": _fec_api.VERSION,
                       **{k: v for k, v in ADAPTERS["fec_api"].items() if k != "status"}}
