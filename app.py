# -*- coding: utf-8 -*-
# auth_portal_app/app.py
from __future__ import annotations

# ============================================================
# imports
# ============================================================
from pathlib import Path
import sys

import streamlit as st

# ============================================================
# パス設定（app.py 用）
# ============================================================
_THIS = Path(__file__).resolve()

APP_DIR = _THIS.parent
PROJ_DIR = _THIS.parents[1]
MONO_ROOT = _THIS.parents[2]

for p in (MONO_ROOT, PROJ_DIR, APP_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

PROJECTS_ROOT = MONO_ROOT
APP_NAME = APP_DIR.name
PAGE_NAME = _THIS.stem

# ============================================================
# navigation icons
# ============================================================
from common_lib.ui.nav_icons import (
    NAV_HOME_ICON, 
    NAV_PORTAL_RETURN_ICON,
    NAV_PROCESS_ICON, 
    NAV_CONSTRUCTION_ICON,
    PAGE_HOME_ICON,
    PAGE_PORTAL_RETURN_ICON,
    NAV_STOP_ICON,
)

# ============================================================
# navigation access
# ============================================================

from common_lib.ui.navigation_access import (
    clean_navigation_groups,
    nav_group,
    nav_page,
    set_navigation_debug_general_user,
)

# ============================================================
# page config
# ============================================================
st.set_page_config(
    page_title="PAIS Portal",
    page_icon="🔐",
    layout="wide",
)

# ============================================================
# DEBUG：navigation表示切替
# ============================================================

# ------------------------------------------------------------
# True:
#   管理者でログインしていても一般ユーザー用navigationを表示
#
# False:
#   実際のログインユーザーの権限に従う
# ------------------------------------------------------------

DEBUG_FORCE_GENERAL_USER = False
#DEBUG_FORCE_GENERAL_USER = True

set_navigation_debug_general_user(
    DEBUG_FORCE_GENERAL_USER
)

# ============================================================
# navigation
# ============================================================
pg = st.navigation(clean_navigation_groups(
    {
        f"{NAV_HOME_ICON}": nav_group(
            [
                st.Page(
                    "pages/00_トップ.py",
                    title="Home",
                    icon=PAGE_HOME_ICON,
                    default=True,
                    url_path="top",
                ),
                st.Page(
                    "pages/03_ユーザー情報登録.py",
                    title="ユーザー情報登録",
                    icon="👤",
                    url_path="03_user_info",
                ),
                nav_page(
                    "pages/110_ログイン.py",
                    title="ログイン",
                    icon="🔐",
                    url_path="110_login",
                    developer_only=True,
                ),
                st.Page(
                    "pages/130_使い方.py",
                    title="PAISの使い方",
                    icon="📘",
                    url_path="130_usage_guide",
                ),
            ]
        ),

        # "👤 ユーザー": [
        #     st.Page("pages/03_ユーザー情報登録.py", title="ユーザー情報登録", icon="👤", url_path="03_user_info"),
        # ],


        f"{NAV_CONSTRUCTION_ICON} メモ（作成中）": nav_group(
            [
                st.Page("pages/05_メモ一覧・検索.py", title="メモ一覧・検索", icon="🔎", url_path="05_memo_search"),
                st.Page("pages/07_メモ作成・編集.py", title="メモ作成・編集", icon="✏️", url_path="07_memo_edit"),
                st.Page("pages/09_AIメモ.py", title="AIメモ", icon="🤖", url_path="09_ai_memo"),
            ],
            developer_only=True,
        ),

        f"{NAV_PROCESS_ICON} インボックス": [
            st.Page("pages/30_インボックス操作.py", title="インボックス操作", icon="📥", url_path="30_inbox"),
            st.Page("pages/35_一括処理.py", title="一括処理", icon="📦", url_path="35_batch"),
        ],

        f"{NAV_PROCESS_ICON} ビューア": [
            st.Page("pages/45_社内文書ビューア.py", title="社内文書ビューア", icon="📚", url_path="45_public_docs"),
            st.Page("pages/42_スライドビューア.py", title="スライドビューア", icon="🖼", url_path="42_slide_viewer"),
            st.Page(
                "pages/140_SKSライブラリ検索.py",
                title="SKSライブラリー検索",
                icon="📚",
                url_path="140_sks_library_search",
            ),
        ],

        f"{NAV_PROCESS_ICON} 問い合わせ": [
            st.Page("pages/56_要望・問い合わせ.py", title="要望・問い合わせ", icon="📮", url_path="56_contact"),
            st.Page(
                "pages/65_社内アンケート.py",
                title="社内アンケート",
                icon="📝",
                url_path="65_internal_survey",
            ),
        ],

        f"{NAV_PORTAL_RETURN_ICON}": [
            st.Page("pages/59_ポータルへ戻る.py", title="ポータルへ戻る", icon=PAGE_PORTAL_RETURN_ICON, url_path="59_ポータルへ戻る"),
        ],


        f"{NAV_STOP_ICON} 管理者用": nav_group(
            [
                st.Page(
                    "pages/88_告知管理.py",
                    title="告知管理",
                    icon="📢",
                    url_path="88_notice_admin",
                ),
                st.Page(
                    "pages/90_問い合わせ管理.py",
                    title="問い合わせ管理",
                    icon="📬",
                    url_path="90_contact_admin",
                ),
                st.Page(
                    "pages/120_アンケート管理.py",
                    title="アンケート管理",
                    icon="📊",
                    url_path="120_survey_admin",
                ),
                st.Page(
                    "pages/92_ユーザー管理.py",
                    title="ユーザー管理",
                    icon="👥",
                    url_path="92_user_admin",
                ),
            ],
            admin_only=True,
        ),
    }
))

# ============================================================
# run
# ============================================================
pg.run()