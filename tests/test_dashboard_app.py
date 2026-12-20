"""Interaction test for the actual Streamlit script (not a screenshot mock)."""
from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

streamlit = pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def _markdown(at: AppTest) -> str:
    return "\n".join(str(item.value) for item in at.markdown)


def test_real_streamlit_script_filters_and_pages() -> None:
    at = AppTest.from_file(str(ROOT / "dashboard" / "app.py"), default_timeout=60).run()
    assert not at.exception
    assert "当前范围 · 54,688 笔订单" in _markdown(at)
    assert "¥337.20万" in _markdown(at)

    # Inclusive March slice: 5,451 total orders (5,150 paid).
    at.date_input[0].set_value((date(2025, 3, 1), date(2025, 3, 31))).run()
    assert not at.exception
    text = _markdown(at)
    assert "当前范围 · 5,451 笔订单" in text
    assert "支付订单量" in text and "5,150 单" in text

    at.selectbox[0].set_value("上海").run()
    assert not at.exception
    assert "当前范围 · 1,266 笔订单" in _markdown(at)

    at.selectbox[1].set_value("休闲正餐").run()
    assert not at.exception
    assert "当前范围 · 335 笔订单" in _markdown(at)
    assert "¥2.86万" in _markdown(at)

    at.radio[0].set_value("履约分析").run()
    assert not at.exception
    assert "履约核心指标" in _markdown(at)

    at.radio[0].set_value("营销活动 & A/B 实验").run()
    assert not at.exception
    assert "业务判断：不建议按当前补贴力度全量扩量" in _markdown(at)
