import csv
import subprocess
import sys
from pathlib import Path

import pytest


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def run_cli_command(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "dtcops.cli", *args],
        cwd=PROJECT_ROOT,
        check=False,
        capture_output=True,
        text=True,
    )


def test_roi_command_runs_against_sales_sample():
    result = run_cli_command("roi", "examples/sales_sample.csv")

    assert result.returncode == 0
    assert "ROI Summary" in result.stdout
    assert "Profitable" in result.stdout


def test_profit_command_runs_against_sales_sample():
    result = run_cli_command("profit", "examples/sales_sample.csv")

    assert result.returncode == 0
    assert "Profit Summary" in result.stdout
    assert "Net Profit" in result.stdout


def test_inventory_command_runs_against_inventory_sample():
    result = run_cli_command("inventory", "examples/inventory_sample.csv")

    assert result.returncode == 0
    assert "Inventory Summary" in result.stdout
    assert "Reorder Now" in result.stdout


def test_score_command_runs_against_product_research_sample():
    result = run_cli_command("score", "examples/product_research_sample.csv")

    assert result.returncode == 0
    assert "Product Research Scorecard" in result.stdout
    assert "Good" in result.stdout


@pytest.mark.parametrize(
    ("command", "source", "columns", "row_count", "expected"),
    [
        ("roi", "sales_sample.csv", ["metric", "value"], 9, {"metric": "status", "value": "Profitable"}),
        ("profit", "sales_sample.csv", ["metric", "value"], 9, {"metric": "net_profit", "value": 262.3}),
        (
            "inventory", "inventory_sample.csv", ["product", "days_left", "reorder_point", "status"], 3,
            {"product": "Car Seat Gap Organizer", "days_left": "20.0", "reorder_point": "156.0", "status": "Watch"},
        ),
        (
            "score", "product_research_sample.csv", ["product", "weighted_score", "rating"], 4,
            {"product": "Car Seat Gap Organizer", "weighted_score": "7.2", "rating": "Good"},
        ),
    ],
)
def test_csv_report_matches_sample_and_keeps_terminal_output(tmp_path, command, source, columns, row_count, expected):
    before = run_cli_command(command, f"examples/{source}")
    output = tmp_path / "weekly report.csv"
    output.write_text("previous report\n", encoding="utf-8")
    result = run_cli_command(command, f"examples/{source}", "--output", str(output))

    assert before.returncode == result.returncode == 0, result.stdout + result.stderr
    assert result.stdout == before.stdout
    with output.open(encoding="utf-8", newline="") as report:
        reader = csv.DictReader(report)
        assert reader.fieldnames == columns
        rows = list(reader)
    assert len(rows) == row_count
    if expected.get("metric") == "net_profit":
        value = next(row["value"] for row in rows if row["metric"] == "net_profit")
        assert float(value) == pytest.approx(expected["value"])
    else:
        assert expected in rows


def test_inventory_no_sales_round_trips_a_quoted_product(tmp_path):
    source = tmp_path / "inventory.csv"
    source.write_text(
        'product,current_inventory,avg_daily_sales,lead_time_days,safety_stock\n"SKU-0007, Large",10,0,1,2\n',
        encoding="utf-8",
    )
    output = tmp_path / "report.csv"
    result = run_cli_command("inventory", str(source), "--output", str(output))
    assert result.returncode == 0, result.stdout + result.stderr
    with output.open(encoding="utf-8", newline="") as report:
        assert list(csv.DictReader(report)) == [
            {"product": "SKU-0007, Large", "days_left": "No sales", "reorder_point": "2.0", "status": "Healthy"}
        ]


def test_empty_inventory_report_keeps_its_schema(tmp_path):
    source = tmp_path / "inventory.csv"
    source.write_text("product,current_inventory,avg_daily_sales,lead_time_days,safety_stock\n", encoding="utf-8")
    output = tmp_path / "report.csv"
    result = run_cli_command("inventory", str(source), "--output", str(output))
    assert result.returncode == 0, result.stdout + result.stderr
    assert "No rows found." in result.stdout
    assert output.read_text(encoding="utf-8") == "product,days_left,reorder_point,status\n"


def test_export_does_not_replace_its_input(tmp_path):
    source = tmp_path / "sales.csv"
    sample = (PROJECT_ROOT / "examples" / "sales_sample.csv").read_bytes()
    source.write_bytes(sample)

    result = run_cli_command("profit", str(source), "--output", str(source))
    assert result.returncode == 1
    assert "input CSV" in result.stdout
    assert source.read_bytes() == sample


def test_failed_export_removes_only_its_temporary_file(tmp_path):
    output = tmp_path / "report.csv"
    output.mkdir()
    keep = output / "unrelated.txt"
    keep.write_text("keep", encoding="utf-8")

    result = run_cli_command("profit", "examples/sales_sample.csv", "--output", str(output))
    assert result.returncode == 1
    assert "Could not write CSV" in result.stdout
    assert keep.read_text(encoding="utf-8") == "keep"
    assert list(tmp_path.iterdir()) == [output]


def test_profit_help_describes_output_option():
    result = run_cli_command("profit", "--help")
    assert result.returncode == 0, result.stderr
    assert "--output" in result.stdout
    assert "Write a CSV report." in result.stdout


@pytest.mark.parametrize(
    ("command", "columns", "values", "numeric_column", "expected_numeric"),
    [
        ("inventory", "current_inventory,avg_daily_sales,lead_time_days,safety_stock", "10,2,1,2", "days_left", "5.0"),
        ("score", "demand_score,margin_score,competition_score,pain_point_score,differentiation_score",
         "8,7,6,8,7", "weighted_score", "7.2"),
    ],
)
def test_product_formula_prefix_is_exported_as_text(
    tmp_path, command, columns, values, numeric_column, expected_numeric
):
    names = ["=1+1", "  =1+1", "＝1+1", "Ordinary SKU-01"]
    source = tmp_path / "products.csv"
    source.write_text(
        f"product,{columns}\n" + "".join(f"{name},{values}\n" for name in names),
        encoding="utf-8",
    )
    output = tmp_path / "report.csv"
    result = run_cli_command(command, str(source), "--output", str(output))
    assert result.returncode == 0, result.stdout + result.stderr
    assert "=1+1" in result.stdout
    with output.open(encoding="utf-8", newline="") as report:
        rows = list(csv.DictReader(report))
    assert [row["product"] for row in rows] == ["'" + name for name in names[:3]] + names[3:]
    assert [row[numeric_column] for row in rows] == [expected_numeric] * 4


def test_csv_preserves_negative_profit_values(tmp_path):
    source = tmp_path / "sales.csv"
    source.write_text(
        "date,product,revenue,ad_spend,cogs,shipping,platform_fee,units_sold\n"
        "2026-12-01,Synthetic SKU,50,5,60,10,5,1\n",
        encoding="utf-8",
    )
    output = tmp_path / "report.csv"
    result = run_cli_command("profit", str(source), "--output", str(output))
    assert result.returncode == 0, result.stdout + result.stderr
    with output.open(encoding="utf-8", newline="") as report:
        by_metric = {row["metric"]: row["value"] for row in csv.DictReader(report)}
    assert by_metric["net_profit"] == "-30.0"

