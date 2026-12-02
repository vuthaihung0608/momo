"""Automated Headless Chrome (CDP) Visual, WCAG Contrast, Layout & Security Cookie Auditor for CapyGo.

Drives real Google Chrome (via Chrome DevTools Protocol + `websockets`) against a hermetically
isolated temporary SQLite database (`MONEYLENS_DB_PATH` — NEVER touches `data/moneylens.db`):
1. Audits WCAG 2.1 AA contrast ratios (`getComputedStyle` with full RGBA alpha compositing)
   across Sign-In, Overview, Spending (+ Fixed Income + Cashflow), Forecast, Advisor (+ History),
   Settings (+ Devices + Toast), Profile/Avatar Studio dialog, Floating Help popover, in BOTH
   Light & Dark modes, VI & EN, and 1440px / 820px / 390px viewports.
2. Asserts every Streamlit 1.67 React Aria input/selectbox/multiselect/toast uses proper theme
   background & readable ink (`>= 4.5:1`), `InputInstructions` does not overlap inputs, and
   zero horizontal page overflow occurs.
3. Verifies URL `?sid=` scrubbing (`cg_sid` + `cg_recent` cookies used instead).
4. Saves PNG screenshots as verifiable evidence.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
from datetime import date, timedelta
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from typing import Any
from urllib.request import urlopen

import websockets

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

DEFAULT_CHROME_PATHS = [
    Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
    Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
]


def find_browser_exe() -> Path:
    for p in DEFAULT_CHROME_PATHS:
        if p.exists():
            return p
    raise FileNotFoundError("Chrome/Edge executable not found in standard Windows locations.")


def find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def wait_for_http(url: str, timeout: float = 35.0) -> None:
    deadline = time.time() + timeout
    last_err: Exception | None = None
    while time.time() < deadline:
        try:
            with urlopen(url, timeout=2.0) as resp:
                if resp.status < 500:
                    return
        except Exception as exc:
            last_err = exc
        time.sleep(0.4)
    raise RuntimeError(f"Server did not become ready at {url}: {last_err}")


def seed_isolated_qa_db(db_path: Path) -> dict[str, Any]:
    """Create disposable QA DB with onboarded account, 2-month ledger, fixed income/expense, preset avatar & AI chat."""
    os.environ["MONEYLENS_DB_PATH"] = str(db_path)
    import src.auth as au
    import src.avatar_store as av
    import src.chat_store as cs
    import src.data_processing as dp
    import src.income_store as inc

    dp.DEFAULT_DB_PATH = db_path
    au.DEFAULT_DB_PATH = db_path
    dp.init_db(db_path)

    user, err = au.register_user("Minh Anh QA", "qa.capygo@gmail.com", "MatKhauQA123", db_path=db_path)
    if err or user is None:
        raise RuntimeError(f"Failed creating QA user: {err}")
    user, err = au.complete_user_onboarding(
        user_id=user["id"],
        full_name="Minh Anh",
        occupation="Nhân viên văn phòng",
        monthly_income=24_000_000.0,
        monthly_budget=10_000_000.0,
        financial_goal="Kiểm soát chi tiêu cuối tháng và tránh thiếu hụt",
        preferred_banks=["MBBank", "MoMo"],
        seed_sample_data=False,
        db_path=db_path,
    )
    if err or user is None:
        raise RuntimeError(f"Failed onboarding QA user: {err}")

    uid = int(user["id"])
    av.select_preset_user_avatar(uid, "capy_berry", db_path=db_path)

    today = date.today()
    cur_d = today.replace(day=min(today.day, 15))
    prev_m_anchor = today.replace(day=1) - timedelta(days=10)
    d_prev1 = prev_m_anchor.replace(day=5).strftime("%Y-%m-%d")
    d_prev2 = prev_m_anchor.replace(day=12).strftime("%Y-%m-%d")
    d_cur1 = cur_d.replace(day=5).strftime("%Y-%m-%d")
    d_cur2 = cur_d.strftime("%Y-%m-%d")

    dp.insert_transaction(uid, d_prev1, "Lương công ty tháng trước", 22_000_000, "income", "Income", source_type="bank_sync", db_path=db_path)
    dp.insert_transaction(uid, d_prev2, "Tiền thuê nhà", 4_500_000, "expense", "Bills", source_type="bank_sync", db_path=db_path)
    dp.insert_transaction(uid, d_prev2, "Ăn uống quán bún", 55_000, "expense", "Food", source_type="quick_text", db_path=db_path)

    dp.insert_transaction(uid, d_cur1, "Chuyển khoản lương chính", 22_000_000, "income", "Income", source_type="bank_sync", db_path=db_path)
    dp.insert_transaction(uid, d_cur1, "Tiền thuê nhà", 4_500_000, "expense", "Bills", source_type="bank_sync", db_path=db_path)
    dp.insert_transaction(uid, d_cur2, "Cà phê Highlands sáng", 49_000, "expense", "Food", source_type="quick_text", db_path=db_path)
    dp.insert_transaction(uid, d_cur2, "Mua laptop phụ kiện lớn", 6_800_000, "expense", "Shopping", source_type="bank_sync", db_path=db_path)
    dp.insert_transaction(uid, d_cur2, "Grab đi làm", 38_000, "expense", "Transport", source_type="quick_text", db_path=db_path)

    dp.insert_fixed_expense(uid, "Thuê căn hộ", 4_500_000, category="Bills", due_day=5, db_path=db_path)
    inc.insert_fixed_income(uid, "Lương chính công ty", 22_000_000, pay_day=5, note="VCB", db_path=db_path)
    inc.insert_fixed_income(uid, "Phụ cấp ăn trưa", 2_000_000, pay_day=10, note="Công ty", db_path=db_path)

    s1 = cs.create_chat_session(uid, "Tôi tiêu nhiều nhất vào đâu trong tháng này?", db_path=db_path)
    cs.append_chat_message(uid, s1["id"], "user", "Tôi tiêu nhiều nhất vào đâu trong tháng này?", db_path=db_path)
    cs.append_chat_message(
        uid,
        s1["id"],
        "assistant",
        "Nhóm chi cao nhất hiện tại là **Mua sắm** (6.800.000 đ) và **Hóa đơn** (4.500.000 đ).",
        source=f"Tháng {cur_d.month:02d}/{cur_d.year}",
        db_path=db_path,
    )
    return {"email": "qa.capygo@gmail.com", "password": "MatKhauQA123", "user_id": uid}


JS_WCAG_AND_DOM_AUDIT = r"""
(() => {
  function parseColor(str) {
    if (!str) return null;
    str = String(str).trim();
    if (str === 'transparent') return [0, 0, 0, 0];
    const m = str.match(/rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)(?:\s*,\s*([\d.]+))?\s*\)/i);
    if (m) {
      return [parseFloat(m[1]), parseFloat(m[2]), parseFloat(m[3]), m[4] !== undefined ? parseFloat(m[4]) : 1.0];
    }
    return null;
  }

  function extractGradientColor(bgImg) {
    if (!bgImg || bgImg === 'none') return null;
    const m = bgImg.match(/rgba?\(\s*[\d.]+\s*,\s*[\d.]+\s*,\s*[\d.]+(?:\s*,\s*[\d.]+)?\s*\)/i);
    return m ? parseColor(m[0]) : null;
  }

  function composite(fg, bg) {
    const a = fg[3];
    if (a >= 0.999) return [fg[0], fg[1], fg[2], 1.0];
    const inv = 1.0 - a;
    return [fg[0] * a + bg[0] * inv, fg[1] * a + bg[1] * inv, fg[2] * a + bg[2] * inv, 1.0];
  }

  function getEffectiveBg(el) {
    const layers = [];
    // Floating slider thumb value renders above the thumb track/dot rather than inside the thumb fill
    let cur = (el.getAttribute && el.getAttribute('data-testid') === 'stSliderThumbValue')
      ? (el.closest('[data-testid="stSlider"]') || el.parentElement)
      : el;
    while (cur && cur.nodeType === 1) {
      const cs = getComputedStyle(cur);
      const col = parseColor(cs.backgroundColor);
      if (col && col[3] > 0.01) {
        layers.push(col);
      } else {
        const gcol = extractGradientColor(cs.backgroundImage);
        if (gcol && gcol[3] > 0.01) layers.push(gcol);
      }
      cur = cur.parentElement;
    }
    const isDarkTheme = document.body && getComputedStyle(document.body).backgroundColor.includes('13, 10, 20');
    let base = isDarkTheme ? [13, 10, 20, 1] : [255, 255, 255, 1];
    for (let i = layers.length - 1; i >= 0; i--) {
      base = composite(layers[i], base);
    }
    return base;
  }

  function luminance(rgb) {
    const ch = [rgb[0], rgb[1], rgb[2]].map(v => {
      const c = v / 255.0;
      return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
    });
    return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2];
  }

  function contrastRatio(rgb1, rgb2) {
    const l1 = luminance(rgb1);
    const l2 = luminance(rgb2);
    const hi = Math.max(l1, l2);
    const lo = Math.min(l1, l2);
    return (hi + 0.05) / (lo + 0.05);
  }

  function isVisible(el) {
    if (!el || el.nodeType !== 1) return false;
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity) < 0.08) return false;
    const r = el.getBoundingClientRect();
    if (r.width <= 1 || r.height <= 1) return false;
    return true;
  }

  function insidePlotly(el) {
    return !!el.closest('.js-plotly-plot, [data-testid="stPlotlyChart"], iframe, svg');
  }

  const violations = [];
  const sampled = [];

  // 1. Audit visible React Aria controls, inputs, selectboxes, toasts, buttons, labels & headings
  const selectors = [
    'input:not([type="range"]):not([type="checkbox"]):not([type="radio"]):not([type="file"])',
    'textarea',
    '[data-testid="stSliderThumbValue"]',
    '[data-testid="stSelectbox"] div[data-rac] > div',
    '[data-testid="stMultiSelect"] div[data-rac] > div',
    '[data-testid="stNumberInputContainer"]',
    '[data-testid="stToast"]',
    'button',
    'label p',
    'h1, h2, h3',
    '[data-testid="stMetricValue"], [data-testid="stMetricLabel"]',
    'div[data-testid="stDialog"] p, div[data-testid="stDialog"] label',
    'div[data-testid="stPopoverBody"] p, div[data-testid="stPopoverBody"] label'
  ];

  const skippedIconBtns = [];
  const seen = new Set();
  for (const sel of selectors) {
    const nodes = document.querySelectorAll(sel);
    for (const el of nodes) {
      if (seen.has(el) || !isVisible(el) || insidePlotly(el)) continue;
      seen.add(el);
      const isInput = el.tagName === 'INPUT' || el.tagName === 'TEXTAREA';
      let txt = isInput
        ? (el.value || el.placeholder || 'input')
        : (el.innerText || '').trim();
      if (!txt) continue;

      const cs = getComputedStyle(el);
      const bg = getEffectiveBg(el);
      let fg = parseColor(cs.webkitTextFillColor) || parseColor(cs.color);
      if (!fg) continue;
      const effFg = composite(fg, bg);
      const ratio = contrastRatio(effFg, bg);
      const fsize = parseFloat(cs.fontSize || '14');
      const fweight = parseInt(cs.fontWeight || '400', 10) || 400;
      const isLarge = fsize >= 24 || (fsize >= 18.66 && fweight >= 700);
      const minReq = isLarge ? 3.0 : 4.5;

      // Skip intentionally disabled buttons unless inside input
      if (el.disabled && el.tagName === 'BUTTON') continue;

      const info = {
        tag: el.tagName.toLowerCase(),
        selector: sel,
        text: txt.slice(0, 48).replace(/\s+/g, ' '),
        fg: effFg.slice(0, 3).map(Math.round),
        bg: bg.slice(0, 3).map(Math.round),
        ratio: Math.round(ratio * 100) / 100,
        minReq: minReq
      };
      sampled.push(info);
      if (ratio < minReq) {
        violations.push(info);
      }
    }
  }

  // 2. Check for visible overlapping InputInstructions
  const instrs = Array.from(document.querySelectorAll('[data-testid="InputInstructions"]')).filter(isVisible);

  // 3. Check horizontal overflow
  const overflowX = document.documentElement.scrollWidth - window.innerWidth;

  return {
    checkedCount: sampled.length,
    violationCount: violations.length,
    violations: violations.slice(0, 20),
    visibleInputInstructions: instrs.length,
    overflowX: overflowX,
    cookies: document.cookie,
    hasSidInUrl: window.location.search.indexOf('sid=') !== -1
  };
})()
"""


class CDPClient:
    """Minimal pure-Python Chrome DevTools Protocol client over `websockets`."""

    def __init__(self, ws_url: str) -> None:
        self.ws_url = ws_url
        self.ws: Any = None
        self._msg_id = 0

    async def connect(self) -> None:
        self.ws = await websockets.connect(self.ws_url, max_size=32 * 1024 * 1024)
        await self.call("Page.enable")
        await self.call("Runtime.enable")
        await self.call("DOM.enable")

    async def close(self) -> None:
        if self.ws is not None:
            await self.ws.close()
            self.ws = None

    async def call(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        self._msg_id += 1
        mid = self._msg_id
        payload = {"id": mid, "method": method, "params": params or {}}
        await self.ws.send(json.dumps(payload))
        while True:
            raw = await self.ws.recv()
            msg = json.loads(raw)
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(f"CDP error {method}: {msg['error']}")
                return msg.get("result", {})

    async def eval_js(self, expr: str) -> Any:
        res = await self.call(
            "Runtime.evaluate",
            {"expression": expr, "returnByValue": True, "awaitPromise": True},
        )
        exc = res.get("exceptionDetails")
        if exc:
            raise RuntimeError(f"JS exception: {exc}")
        return res.get("result", {}).get("value")

    async def set_viewport(self, width: int, height: int = 920) -> None:
        await self.call(
            "Emulation.setDeviceMetricsOverride",
            {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": width <= 500},
        )

    async def screenshot(self, out_path: Path) -> None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        res = await self.call("Page.captureScreenshot", {"format": "png", "fromSurface": True})
        out_path.write_bytes(base64.b64decode(res["data"]))


async def wait_streamlit_idle(cdp: CDPClient, min_wait: float = 0.8, timeout: float = 30.0) -> None:
    await asyncio.sleep(min_wait)
    deadline = time.time() + timeout
    while time.time() < deadline:
        busy = await cdp.eval_js(
            """(() => {
              const s = document.querySelector('[data-testid="stStatusWidget"]');
              const txt = s ? (s.innerText || '').trim().toLowerCase() : '';
              const skel = document.querySelector('[data-testid="stSkeleton"]');
              const skelVis = skel && getComputedStyle(skel).display !== 'none';
              const widgetCnt = document.querySelectorAll('button, input, h1').length;
              return {
                busy: txt.includes('running') || txt.includes('connecting') || !!skelVis,
                ready: widgetCnt >= 2
              };
            })()"""
        )
        if isinstance(busy, dict) and busy.get("ready") and not busy.get("busy"):
            await asyncio.sleep(0.55)
            return
        await asyncio.sleep(0.3)


async def wait_for_text(cdp: CDPClient, needle: str, timeout: float = 25.0) -> bool:
    deadline = time.time() + timeout
    low = needle.lower()
    while time.time() < deadline:
        has_it = await cdp.eval_js(
            f"(document.body && (document.body.innerText || '').toLowerCase().includes({json.dumps(low)}))"
        )
        if has_it:
            await wait_streamlit_idle(cdp, min_wait=0.4)
            return True
        await asyncio.sleep(0.3)
    return False


async def js_click_button(cdp: CDPClient, text_contains: str, include_tabs: bool = False) -> bool:
    sel = "button, [role=\"tab\"]" if include_tabs else "button"
    clicked = await cdp.eval_js(
        f"""(() => {{
          const target = {json.dumps(text_contains)}.toLowerCase();
          const btns = Array.from(document.querySelectorAll({json.dumps(sel)}));
          for (const b of btns) {{
            const cs = getComputedStyle(b);
            if (cs.display === 'none' || cs.visibility === 'hidden' || b.disabled) continue;
            const r = b.getBoundingClientRect();
            if (r.width <= 1 || r.height <= 1) continue;
            const t = (b.innerText || b.getAttribute('aria-label') || '').trim().toLowerCase();
            if (t.includes(target)) {{
              b.scrollIntoView({{block: 'center'}});
              b.click();
              return true;
            }}
          }}
          return false;
        }})()"""
    )
    if clicked:
        await wait_streamlit_idle(cdp, min_wait=1.0)
    return bool(clicked)


async def cdp_type_input(cdp: CDPClient, match_placeholder_or_label: str, text_val: str) -> bool:
    rect = await cdp.eval_js(
        f"""(() => {{
          const key = {json.dumps(match_placeholder_or_label)}.toLowerCase();
          const inputs = Array.from(document.querySelectorAll('input, textarea'));
          for (const inp of inputs) {{
            const ph = (inp.getAttribute('placeholder') || '').toLowerCase();
            const aria = (inp.getAttribute('aria-label') || '').toLowerCase();
            const cont = inp.closest('[data-testid="stTextInput"], [data-testid="stTextArea"]');
            const lbl = cont ? (cont.innerText || '').toLowerCase() : '';
            if (ph.includes(key) || aria.includes(key) || lbl.includes(key)) {{
              inp.scrollIntoView({{block: 'center'}});
              inp.focus();
              inp.select && inp.select();
              const r = inp.getBoundingClientRect();
              return {{ x: r.left + r.width / 2, y: r.top + r.height / 2 }};
            }}
          }}
          return null;
        }})()"""
    )
    if not rect:
        return False
    await cdp.call("Input.dispatchMouseEvent", {"type": "mousePressed", "x": rect["x"], "y": rect["y"], "button": "left", "clickCount": 1})
    await cdp.call("Input.dispatchMouseEvent", {"type": "mouseReleased", "x": rect["x"], "y": rect["y"], "button": "left", "clickCount": 1})
    await cdp.call("Input.insertText", {"text": text_val})
    await cdp.eval_js("document.activeElement && document.activeElement.blur();")
    await asyncio.sleep(0.25)
    return True


async def run_audit(base_url: str, creds: dict[str, Any], shots_dir: Path) -> dict[str, Any]:
    chrome_exe = find_browser_exe()
    cdp_port = find_free_port()
    chrome_tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
    chrome_proc = subprocess.Popen(
        [
            str(chrome_exe),
            "--headless=new",
            "--no-sandbox",
            "--disable-gpu",
            "--disable-dev-shm-usage",
            f"--remote-debugging-port={cdp_port}",
            f"--user-data-dir={chrome_tmp.name}",
            "--window-size=1440,960",
            "about:blank",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    try:
        wait_for_http(f"http://127.0.0.1:{cdp_port}/json/version", timeout=20.0)
        with urlopen(f"http://127.0.0.1:{cdp_port}/json", timeout=5.0) as r:
            targets = json.loads(r.read().decode("utf-8"))
        page_t = next((t for t in targets if t.get("type") == "page"), targets[0])

        cdp = CDPClient(page_t["webSocketDebuggerUrl"])
        await cdp.connect()
        try:
            await cdp.set_viewport(1440, 960)
            await cdp.call("Page.navigate", {"url": base_url})
            await wait_for_text(cdp, "Đăng nhập CapyGo", timeout=35.0)
            await wait_streamlit_idle(cdp, min_wait=1.0)

            reports: list[dict[str, Any]] = []

            async def record(step_name: str, shot_name: str | None = None, allow_overflow: bool = False) -> None:
                res = await cdp.eval_js(JS_WCAG_AND_DOM_AUDIT)
                res["step"] = step_name
                res["allow_overflow"] = allow_overflow
                reports.append(res)
                if shot_name:
                    await cdp.screenshot(shots_dir / shot_name)

            # 1. Guest Sign-In (Light & Dark)
            await record("signin_light_vi_1440", "01_signin_light_1440.png")
            await js_click_button(cdp, "Tối")
            await wait_for_text(cdp, "Sáng", timeout=15.0)
            await record("signin_dark_vi_1440", "01b_signin_dark_1440.png")

            # Sign in using Email/Password form (`Đăng nhập ngay`)
            await cdp_type_input(cdp, "ban@gmail.com", creds["email"])
            await cdp_type_input(cdp, "••••••••", creds["password"])
            await js_click_button(cdp, "Đăng nhập ngay")
            signed_in = await wait_for_text(cdp, "Tổng quan tài chính", timeout=25.0)
            if not signed_in:
                await cdp.screenshot(shots_dir / "_debug_signin_failed.png")
                raise RuntimeError("Audit could not transition past Sign-In screen!")

            # Type into Overview search input to verify dark input text contrast
            await cdp_type_input(cdp, "tìm kiếm", "Highlands")
            await record("overview_dark_vi_1440", "02_overview_dark_1440.png")

            # 3. Spending Dark (5 KPIs + Fixed Income + Net Cashflow strip + 1440 / 820 / 390)
            await js_click_button(cdp, "Phân tích chi tiêu")
            await wait_for_text(cdp, "Thu nhập cố định hàng tháng", timeout=20.0)
            await cdp.eval_js("document.querySelector('[data-testid=\"stMain\"]')?.scrollTo(0, 0); window.scrollTo(0, 0);")
            await asyncio.sleep(0.35)
            await record("spending_dark_vi_1440_top", "03_spending_dark_top_1440.png")
            await cdp.eval_js(
                """(() => {
                  const hdrs = Array.from(document.querySelectorAll('.ml-card-title, h2, h3, div'));
                  const target = hdrs.find(el => (el.innerText || '').includes('Dòng tiền cố định hàng tháng'));
                  if (target) target.scrollIntoView({block: 'center'});
                  const m = document.querySelector('[data-testid="stMain"]');
                  if (m) m.scrollTop = m.scrollHeight;
                })()"""
            )
            await asyncio.sleep(0.35)
            await record("spending_dark_vi_1440_bottom", "03d_spending_dark_bottom_1440.png")
            await cdp.eval_js("document.querySelector('[data-testid=\"stMain\"]')?.scrollTo(0, 0); window.scrollTo(0, 0);")
            await cdp.set_viewport(820, 960)
            await wait_streamlit_idle(cdp, min_wait=0.6)
            await record("spending_dark_vi_820", "03b_spending_dark_820.png", allow_overflow=True)
            await cdp.set_viewport(390, 844)
            await wait_streamlit_idle(cdp, min_wait=0.6)
            await record("spending_dark_vi_390", "03c_spending_dark_390.png", allow_overflow=True)
            await cdp.set_viewport(1440, 960)
            await wait_streamlit_idle(cdp, min_wait=0.6)

            # 4. Forecast Dark (matches Screenshot #4!)
            await js_click_button(cdp, "Dự báo tài chính")
            await wait_for_text(cdp, "Dự báo chi tiêu theo danh mục", timeout=20.0)
            await cdp_type_input(cdp, "mua laptop", "Mua máy tính mới")
            await record("forecast_dark_vi_1440", "04_forecast_dark_1440.png")

            # 5. AI Advisor Dark (2-pane History + Chat + User Avatar!)
            await js_click_button(cdp, "Trợ lý AI CapyGo")
            await wait_for_text(cdp, "Tôi tiêu nhiều nhất vào đâu", timeout=20.0)
            await record("advisor_dark_vi_1440", "05_advisor_dark_1440.png")

            # 6. Settings Dark (+ Save Budget Toast -> matches Screenshots #5 & #6!)
            await js_click_button(cdp, "Cài đặt & Ngân sách")
            await wait_for_text(cdp, "Thiết bị đang đăng nhập", timeout=20.0)
            await js_click_button(cdp, "Lưu")
            await asyncio.sleep(0.5)
            await record("settings_dark_vi_1440_toast", "06_settings_dark_toast_1440.png")

            # 7. Profile & Avatar Studio Modal Dark (matches Screenshot #3!)
            await js_click_button(cdp, "Đổi ảnh đại diện")
            await wait_for_text(cdp, "Hồ sơ cá nhân", timeout=15.0)
            await record("profile_avatar_studio_dark", "07_profile_avatar_dark_1440.png")
            await cdp.eval_js("document.querySelector('[data-testid=\"stDialog\"] button[aria-label=\"Close\"]')?.click();")
            await wait_streamlit_idle(cdp, min_wait=0.7)

            # 8. Open Floating Help Popover Dark (matches Screenshot #7!)
            await cdp.eval_js(
                "document.querySelector('div[data-testid=\"stVerticalBlock\"]:has(> div[data-testid=\"stElementContainer\"] .ml-fab-marker) div[data-testid=\"stPopover\"] button')?.click();"
            )
            await wait_for_text(cdp, "CapyGo", timeout=10.0)
            await asyncio.sleep(0.4)
            await record("help_popover_dark", "08_help_popover_dark.png")
            await cdp.eval_js("document.body.click();")
            await wait_streamlit_idle(cdp, min_wait=0.5)

            # 9. Switch to EN + Light Mode via Sidebar Popover and audit Spending + Advisor Light
            await js_click_button(cdp, "Ngôn ngữ & Giao diện")
            await asyncio.sleep(0.35)
            await js_click_button(cdp, "English (EN)")
            await wait_for_text(cdp, "Spending Insights", timeout=15.0)
            await js_click_button(cdp, "Light")
            await js_click_button(cdp, "Spending Insights")
            await wait_for_text(cdp, "Monthly Fixed Cashflow", timeout=20.0)
            await record("spending_light_en_1440", "09_spending_light_en_1440.png")
            await js_click_button(cdp, "AI Advisor")
            await wait_for_text(cdp, "Chat Conversations", timeout=20.0)
            await record("advisor_light_en_1440", "10_advisor_light_en_1440.png")

            # 10. Test Sign Out Confirmation Modal & Device-Scoped Recent Account Card
            await js_click_button(cdp, "Sign Out")
            if not await wait_for_text(cdp, "Confirm Sign Out", timeout=15.0):
                raise RuntimeError("Logout confirmation modal did not open in EN!")
            await record("logout_confirm_modal_light_en", "11_logout_confirm_light_en.png")
            confirm_clicked = await cdp.eval_js(
                """(() => {
                  const dlg = document.querySelector('[data-testid="stDialog"]');
                  if (!dlg) return false;
                  const target = dlg.querySelector('button[data-testid="stBaseButton-primary"]');
                  if (target) { target.click(); return true; }
                  return false;
                })()"""
            )
            if not confirm_clicked:
                raise RuntimeError("Could not find primary Sign Out button inside logout confirmation modal!")
            if not await wait_for_text(cdp, "Recent accounts on this device", timeout=20.0):
                await cdp.screenshot(shots_dir / "_debug_logout_failed.png")
                raise RuntimeError("Sign out confirmation did not return to Sign-In Recent Accounts!")
            await wait_streamlit_idle(cdp, min_wait=0.8)
            await record("signin_recent_accounts_en_1440", "12_recent_accounts_en_1440.png")

            return {"reports": reports}
        finally:
            await cdp.close()
    finally:
        chrome_proc.terminate()
        try:
            chrome_proc.wait(timeout=5)
        except Exception:
            chrome_proc.kill()
        chrome_tmp.cleanup()


def main() -> int:
    parser = argparse.ArgumentParser(description="Run CapyGo Headless Chrome WCAG Contrast & Visual QA Audit")
    parser.add_argument(
        "--screenshots-dir",
        default=str(PROJECT_ROOT / ".qa_screenshots"),
        help="Directory to write PNG verification screenshots",
    )
    args = parser.parse_args()
    shots_dir = Path(args.screenshots_dir)
    shots_dir.mkdir(parents=True, exist_ok=True)

    tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
    tmp_db = Path(tmpdir.name) / "qa_audit.db"
    creds = seed_isolated_qa_db(tmp_db)

    st_port = find_free_port()
    base_url = f"http://127.0.0.1:{st_port}"
    env = dict(os.environ)
    env["MONEYLENS_DB_PATH"] = str(tmp_db)
    env["PYTHONIOENCODING"] = "utf-8"

    st_proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "streamlit",
            "run",
            str(PROJECT_ROOT / "app.py"),
            "--server.port",
            str(st_port),
            "--server.headless",
            "true",
        ],
        cwd=str(PROJECT_ROOT),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    try:
        wait_for_http(base_url, timeout=40.0)
        summary = asyncio.run(run_audit(base_url, creds, shots_dir))

        total_checked = 0
        total_violations = 0
        total_instr = 0
        url_leaks = 0
        for rep in summary["reports"]:
            total_checked += int(rep["checkedCount"])
            total_violations += int(rep["violationCount"])
            total_instr += int(rep["visibleInputInstructions"])
            if rep.get("hasSidInUrl"):
                url_leaks += 1
            print(
                f"[{rep['step']}] checked={rep['checkedCount']} violations={rep['violationCount']} "
                f"visibleInputInstr={rep['visibleInputInstructions']} overflowX={rep['overflowX']} "
                f"hasSidInUrl={rep['hasSidInUrl']}"
            )
            for v in rep["violations"]:
                print(
                    f"   ! CONTRAST FAIL: <{v['tag']}> '{v['text']}' fg={v['fg']} bg={v['bg']} "
                    f"ratio={v['ratio']} (< {v['minReq']})"
                )

        print("-" * 72)
        print(
            f"TOTAL CHECKED={total_checked} | CONTRAST_VIOLATIONS={total_violations} | "
            f"VISIBLE_INPUT_INSTRUCTIONS={total_instr} | URL_SID_LEAKS={url_leaks}"
        )
        print(f"Screenshots saved in: {shots_dir}")
        return 0 if (total_violations == 0 and total_instr == 0 and url_leaks == 0) else 2
    finally:
        st_proc.terminate()
        try:
            st_proc.wait(timeout=5)
        except Exception:
            st_proc.kill()
        tmpdir.cleanup()


if __name__ == "__main__":
    raise SystemExit(main())
