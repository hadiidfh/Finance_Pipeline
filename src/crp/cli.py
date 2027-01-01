"""The one command for people, tests and Airflow: python -m crp <task> --env dev|ci|prod."""

import argparse
import sys
import traceback
from pathlib import Path

from crp.common.errors import PipelineError, UsageError
from crp.common.interrupt import ctrl_c_was_pressed
from crp.common.log import log_event
from crp.common.masking import mask_error
from crp.common.settings import ENVIRONMENTS, load_settings
from crp.tasks import TASKS

SUITES = ("fast", "full", "real")
_EXIT_CODES = """
exit codes:  0 success   1 failure   2 wrong command or setting   3 a blocking check failed
             4 not built yet   75 no connection, also after the retries   130 interrupted
"""


def main(arguments: list[str] | None = None) -> int:
    """Run one command and return its exit code. No traceback is printed: it could quote data (NFR-03)."""
    options = _parser().parse_args(arguments)
    try:
        return _run(options)
    except KeyboardInterrupt:
        return _interrupted(options)
    except Exception as error:  # noqa: BLE001 - every error becomes one masked line and an exit code
        if ctrl_c_was_pressed():
            return _interrupted(options)
        log_event("command_failed", command=options.task, error=mask_error(error), place=_place(error))
        return error.exit_code if isinstance(error, PipelineError) else 1


def _interrupted(options: argparse.Namespace) -> int:
    log_event("command_interrupted", command=options.task)
    return 130


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m crp",
        description="Credit Risk Analytic: from the loan files to the measures for the report.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="steps of a run:\n  " + "\n  ".join(TASKS) + "\n" + _EXIT_CODES,
    )
    parser.add_argument(
        "task",
        choices=[*TASKS, "run", "verify", "add-raw"],
        metavar="task",
        help="one step (see below), run (all steps), verify (test the pipeline) or add-raw (copy source files)",
    )
    parser.add_argument("--env", choices=ENVIRONMENTS, default="dev", help="settings to use (default: dev)")
    parser.add_argument("--vintage", type=int, nargs="+", help="only these vintages (default: all in the settings)")
    parser.add_argument("--run-id", help="identifier of the run (default: a new one, which is printed)")
    parser.add_argument("--source", choices=("kafka", "files"), default="kafka", help="files: without containers")
    parser.add_argument("--mode", choices=("full", "measures-only"), default="full", help="measures-only: from Silver")
    parser.add_argument("--refresh-bls", action="store_true", help="fetch-bls: call the API again")
    parser.add_argument("--from", dest="folder", type=Path, help="add-raw: folder with the downloaded files")
    parser.add_argument("--suite", choices=SUITES, default="fast", help="verify: which checks to run")
    return parser


def _run(options: argparse.Namespace) -> int:
    if options.task == "verify":
        return _verify(options)
    # Spark is imported here, so that --help and wrong options answer at once.
    from crp.common.context import Context, new_run_id
    from crp.tasks import run_all, run_task

    settings = load_settings(options.env)
    ctx = Context(
        settings=settings,
        run_id=options.run_id or new_run_id(),
        vintages=tuple(dict.fromkeys(options.vintage or settings.vintages)),
        source=options.source,
        mode=options.mode,
        refresh_bls=options.refresh_bls,
    )
    if options.task == "add-raw":
        from crp.producer.add_raw import add_raw

        if options.folder is None:
            raise UsageError("add-raw needs --from with the folder of the downloaded files")
        add_raw(ctx, options.folder)
        return 0
    if options.run_id is None:
        log_event("run_id_created", run_id=ctx.run_id)
    if options.task == "run":
        run_all(ctx)
    else:
        run_task(ctx, options.task)
    return 0


def _verify(options: argparse.Namespace) -> int:
    from crp.verify.suites import run_suite

    return run_suite(options.suite, options.env)


def _place(error: BaseException) -> str | None:
    """Return the last own line of code of the error, to find the cause without a traceback."""
    own = [frame for frame in traceback.extract_tb(error.__traceback__) if f"{Path(__file__).parent}" in frame.filename]
    return f"{Path(own[-1].filename).name}:{own[-1].lineno}" if own else None


if __name__ == "__main__":
    sys.exit(main())
