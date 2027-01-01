"""Standard names of sellers and servicers (T-12). Names are mapped only by config/company_mapping.yaml."""

from functools import cache

from pyspark.sql import Column
from pyspark.sql import functions as F

from crp.common.errors import UsageError
from crp.common.settings import CONFIG_FOLDER, read_yaml


@cache
def standard_names() -> dict[str, str]:
    """Return the standard name of each other spelling."""
    names: dict[str, str] = {}
    for standard, spellings in read_yaml(CONFIG_FOLDER / "company_mapping.yaml").items():
        for spelling in spellings:
            if spelling in names or spelling == standard:
                raise UsageError(f"company_mapping.yaml: the spelling {spelling!r} is there twice")
            names[spelling] = standard
    return names


def company_group(name: str) -> Column:
    """Return the standard name, or the name itself if the mapping has no entry for it."""
    entries = [F.lit(text) for pair in standard_names().items() for text in pair]
    return F.coalesce(F.try_element_at(F.create_map(*entries), F.col(name)), F.col(name))
