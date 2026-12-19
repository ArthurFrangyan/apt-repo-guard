"""Trilingual (English default, Russian, Armenian) UI strings & desktop metadata for apt-repo-guard.

Used strictly by the desktop GUI and .desktop files; shell CLI output remains English-only.
Python 3.6+ stdlib only.
"""

import os
from typing import Dict

DEFAULT_LANG = "en"
SUPPORTED_LANGS = ("en", "ru", "hy")

LANG_BUTTON_LABELS = {
    "en": "EN · English",
    "ru": "RU · Русский",
    "hy": "HY · Հայերեն",
}

STRINGS = {
    "en": {
        "app_title": "APT Repo Guard",
        "app_subtitle": "Fixes broken APT repositories and stops stuck Ubuntu shutdown updates",
        "lang_label": "Language:",
        "guide_heading": "What To Do",
        "guide_before_ubuntu": "1. Click the blue button below to safely check your APT mirrors, fix broken archive links, and stop Ubuntu from freezing on shutdown updates.\n2. Your original settings are backed up automatically first — you can undo everything anytime.",
        "guide_before_other": "1. Click the blue button below to test your APT software mirrors and fix any dead archive links (for example on older Raspbian or Debian).\n2. Your original settings are backed up automatically first — you can undo everything anytime.",
        "guide_after": "This computer is already protected, and your original settings are safely backed up. Click below anytime to run a read-only check, or open More Options to restore or uninstall.",
        "status_heading": "System Status",
        "lbl_system": "System",
        "lbl_cli": "App & Command",
        "lbl_autoupdate": "Ubuntu Auto-Updates",
        "lbl_backup": "Original Backup",
        "val_not_installed": "Running portable (not installed yet)",
        "val_installed_v": "Installed (v{ver})",
        "val_installed_deb": "Installed via system package (v{ver})",
        "val_outdated_v": "Installed v{old} -> v{new} available",
        "val_legacy": "Old /opt install -> v{new} available",
        "val_auto_active": "Active (can freeze Ubuntu on shutdown)",
        "val_auto_off": "Blocked (safe)",
        "val_auto_na": "Untouched (non-Ubuntu)",
        "val_backup_sealed": "Saved & protected (undo anytime)",
        "val_backup_none": "Will be saved automatically before any change",
        "btn_apply": "Fix Repositories & Stop Stuck Updates",
        "btn_apply_other": "Fix Broken Repositories",
        "btn_reapply": "Re-apply Repairs",
        "btn_install": "Install to Applications Menu (v{ver})",
        "btn_update": "Update Installed App (v{ver})",
        "btn_diagnose": "Check System Health (Safe, Read-Only)",
        "btn_restore": "Restore Original Backup",
        "btn_uninstall": "Uninstall",
        "btn_refresh": "Refresh",
        "more_options": "More options (Check only, Install to menu, Restore, Uninstall)",
        "more_options_closed": "▸ More options (Check only, Restore, Uninstall)",
        "more_options_open": "▾ More options",
        "primary_hint_before": "Safe: probes mirrors live, backs up originals first, and rolls back automatically if anything fails.",
        "primary_hint_after": "Safe read-only check — makes no changes to your system.",
        "details_title": "Technical Details / Log",
        "ready_hint": "Ready. Click the button above to start.",
        "working": "Working... please wait.",
        "done_ok": "Done! Action completed successfully.",
        "done_err": "Finished with an error. Open Technical Details below for info.",
        "auth_cancelled": "Cancelled — administrator password dialog was closed. Nothing was changed.",
        "confirm_apply_title": "Apply Safe Repairs?",
        "confirm_apply_msg": "Check mirrors live, repair broken links, and block stuck Ubuntu shutdown updates?\nYour original settings are saved in an immutable backup first.",
        "confirm_restore_title": "Restore Original Backup?",
        "confirm_restore_msg": "Restore your computer's exact original APT & update settings from before first install?",
        "confirm_uninstall_title": "Uninstall APT Repo Guard?",
        "confirm_uninstall_msg": "Restore original settings (if active) and remove APT Repo Guard?\nExisting browsers (Chromium 78 / Chrome 77) are never touched.",
        "btn_yes": "Continue",
        "btn_cancel": "Cancel",
    },
    "ru": {
        "app_title": "APT Repo Guard",
        "app_subtitle": "Исправляет нерабочие репозитории APT и отключает зависающие обновления Ubuntu",
        "lang_label": "Язык:",
        "guide_heading": "Что делать",
        "guide_before_ubuntu": "1. Нажмите синюю кнопку ниже, чтобы проверить зеркала APT, исправить старые ссылки и остановить зависание Ubuntu при выключении.\n2. Исходные настройки сначала автоматически сохраняются — всё можно вернуть в любой момент.",
        "guide_before_other": "1. Нажмите синюю кнопку ниже, чтобы проверить зеркала APT и исправить нерабочие архивные ссылки (например, на старых Raspbian и Debian).\n2. Исходные настройки сначала автоматически сохраняются — всё можно вернуть в любой момент.",
        "guide_after": "Этот компьютер уже защищён, а исходные настройки сохранены в резервной копии. Нажмите кнопку ниже для безопасной проверки или откройте «Дополнительно» для восстановления или удаления.",
        "status_heading": "Состояние системы",
        "lbl_system": "Система",
        "lbl_cli": "Программа и команда",
        "lbl_autoupdate": "Автообновления Ubuntu",
        "lbl_backup": "Исходная копия",
        "val_not_installed": "Переносной запуск (не установлено)",
        "val_installed_v": "Установлено (v{ver})",
        "val_installed_deb": "Установлено системным пакетом (v{ver})",
        "val_outdated_v": "Установлена v{old} -> доступна v{new}",
        "val_legacy": "Старая установка /opt -> доступна v{new}",
        "val_auto_active": "Включены (могут зависать при выключении)",
        "val_auto_off": "Отключены (безопасно)",
        "val_auto_na": "Не изменяются (не Ubuntu)",
        "val_backup_sealed": "Сохранена (можно вернуть в любой момент)",
        "val_backup_none": "Будет создана автоматически перед изменениями",
        "btn_apply": "Исправить репозитории и отключить зависающие обновления",
        "btn_apply_other": "Исправить нерабочие репозитории",
        "btn_reapply": "Повторить исправление",
        "btn_install": "Установить в меню приложений (v{ver})",
        "btn_update": "Обновить установленную программу (v{ver})",
        "btn_diagnose": "Проверить состояние (безопасно, только чтение)",
        "btn_restore": "Восстановить исходную копию",
        "btn_uninstall": "Удалить",
        "btn_refresh": "Обновить",
        "more_options": "Дополнительно (Только проверка, Меню, Восстановление, Удаление)",
        "more_options_closed": "▸ Дополнительно (Только проверка, Восстановление, Удаление)",
        "more_options_open": "▾ Дополнительно",
        "primary_hint_before": "Безопасно: проверяет зеркала в сети, сохраняет копию и откатывается при ошибке.",
        "primary_hint_after": "Безопасная проверка без изменения файлов системы.",
        "details_title": "Технические подробности / Журнал",
        "ready_hint": "Готово. Нажмите кнопку выше, чтобы начать.",
        "working": "Выполняется... пожалуйста, подождите.",
        "done_ok": "Готово! Операция успешно завершена.",
        "done_err": "Завершено с ошибкой. Откройте «Технические подробности» ниже.",
        "auth_cancelled": "Отменено — окно ввода пароля закрыто. Ничего не изменено.",
        "confirm_apply_title": "Применить безопасные исправления?",
        "confirm_apply_msg": "Проверить зеркала, исправить нерабочие ссылки и отключить зависающие обновления Ubuntu?\nИсходные настройки сначала будут сохранены в резервную копию.",
        "confirm_restore_title": "Восстановить исходные настройки?",
        "confirm_restore_msg": "Вернуть точные исходные настройки APT и обновлений, которые были до установки?",
        "confirm_uninstall_title": "Удалить APT Repo Guard?",
        "confirm_uninstall_msg": "Восстановить исходные настройки (если активны) и удалить APT Repo Guard?\nУстановленные браузеры (Chromium 78 / Chrome 77) не затрагиваются.",
        "btn_yes": "Продолжить",
        "btn_cancel": "Отмена",
    },
    "hy": {
        "app_title": "APT Repo Guard",
        "app_subtitle": "Ուղղում է չաշխատող APT պահոցները և անջատում Ubuntu-ի կախվող թարմացումները",
        "lang_label": "Լեզու՝",
        "guide_heading": "Ինչ անել",
        "guide_before_ubuntu": "1. Սեղմեք ներքևի կապույտ կոճակը՝ ստուգելու APT պահոցները, ուղղելու հին հղումները և կանխելու Ubuntu-ի կախվելը անջատելիս։\n2. Ձեր սկզբնական կարգավորումները նախ ավտոմատ պահուստավորվում են՝ ցանկացած պահի կարող եք վերականգնել։",
        "guide_before_other": "1. Սեղմեք ներքևի կապույտ կոճակը՝ ստուգելու APT պահոցները և ուղղելու չաշխատող հղումները (օրինակ՝ հին Raspbian կամ Debian համակարգերում)։\n2. Ձեր սկզբնական կարգավորումները նախ ավտոմատ պահուստավորվում են՝ ցանկացած պահի կարող եք վերականգնել։",
        "guide_after": "Այս համակարգիչն արդեն պաշտպանված է, իսկ սկզբնական կարգավորումները պահուստավորված են։ Սեղմեք ներքևում՝ ստուգելու համար, կամ բացեք «Լրացուցիչ» բաժինը՝ վերականգնելու կամ հեռացնելու համար։",
        "status_heading": "Համակարգի վիճակը",
        "lbl_system": "Համակարգ",
        "lbl_cli": "Ծրագիր և հրաման",
        "lbl_autoupdate": "Ubuntu ավտոթարմացում",
        "lbl_backup": "Սկզբնական պահուստ",
        "val_not_installed": "Շարժական գործարկում (դեռ տեղադրված չէ)",
        "val_installed_v": "Տեղադրված է (v{ver})",
        "val_installed_deb": "Տեղադրված է համակարգային փաթեթով (v{ver})",
        "val_outdated_v": "Տեղադրված է v{old} -> հասանելի է v{new}",
        "val_legacy": "Հին /opt տեղադրում -> հասանելի է v{new}",
        "val_auto_active": "Ակտիվ է (կարող է կախվել անջատելիս)",
        "val_auto_off": "Անջատված է (անվտանգ)",
        "val_auto_na": "Անփոփոխ (Ubuntu չէ)",
        "val_backup_sealed": "Պահպանված է (ցանկացած պահի վերականգնելի)",
        "val_backup_none": "Ավտոմատ կպահպանվի փոփոխությունից առաջ",
        "btn_apply": "Ուղղել պահոցները և անջատել կախվող թարմացումները",
        "btn_apply_other": "Ուղղել չաշխատող պահոցները",
        "btn_reapply": "Կրկին կիրառել ուղղումները",
        "btn_install": "Տեղադրել ծրագրերի մենյուում (v{ver})",
        "btn_update": "Թարմացնել տեղադրված ծրագիրը (v{ver})",
        "btn_diagnose": "Ստուգել համակարգը (անվտանգ, միայն ընթերցում)",
        "btn_restore": "Վերականգնել սկզբնական պահուստը",
        "btn_uninstall": "Հեռացնել",
        "btn_refresh": "Թարմացնել",
        "more_options": "Լրացուցիչ (Միայն ստուգում, Մենյու, Վերականգնում, Հեռացում)",
        "more_options_closed": "▸ Լրացուցիչ (Միայն ստուգում, Վերականգնում, Հեռացում)",
        "more_options_open": "▾ Լրացուցիչ",
        "primary_hint_before": "Անվտանգ է՝ ստուգում է հղումները, նախ պահուստավորում է և սխալի դեպքում հետ է բերում։",
        "primary_hint_after": "Անվտանգ ստուգում՝ համակարգի ոչ մի ֆայլ չի փոխվում։",
        "details_title": "Տեխնիկական մանրամասներ / Գրանցամատյան",
        "ready_hint": "Պատրաստ է։ Սեղմեք վերևի կոճակը՝ սկսելու համար։",
        "working": "Կատարվում է... խնդրում ենք սպասել։",
        "done_ok": "Պատրաստ է։ Գործողությունը հաջողությամբ ավարտվեց։",
        "done_err": "Ավարտվեց սխալով։ Բացեք «Տեխնիկական մանրամասներ» բաժինը։",
        "auth_cancelled": "Չեղարկվեց — գաղտնաբառի պատուհանը փակվեց։ Ոչինչ չի փոխվել։",
        "confirm_apply_title": "Կիրառե՞լ անվտանգ ուղղումները",
        "confirm_apply_msg": "Ստուգել պահոցները, ուղղել չաշխատող հղումները և անջատել Ubuntu-ի կախվող թարմացումնե՞րը։\nՍկզբնական կարգավորումները նախ պահպանվում են անձեռնմխելի պահուստում։",
        "confirm_restore_title": "Վերականգնե՞լ սկզբնական պահուստը",
        "confirm_restore_msg": "Վերադարձնե՞լ համակարգչի APT և թարմացումների սկզբնական կարգավորումները։",
        "confirm_uninstall_title": "Հեռացնե՞լ APT Repo Guard-ը",
        "confirm_uninstall_msg": "Վերականգնել սկզբնական կարգավորումները (եթե ակտիվ են) և հեռացնել APT Repo Guard-ը՞։\nՏեղադրված Chromium 78 / Chrome 77 բրաուզերները չեն վնասվի։",
        "btn_yes": "Շարունակել",
        "btn_cancel": "Չեղարկել",
    },
}  # type: Dict[str, Dict[str, str]]


def normalize_lang(code):
    # type: (str) -> str
    clean = (code or "").strip().lower().split("_", 1)[0].split("-", 1)[0]
    return clean if clean in SUPPORTED_LANGS else DEFAULT_LANG


def tr(lang, key, **kwargs):
    # type: (str, str, **object) -> str
    loc = normalize_lang(lang)
    table = STRINGS.get(loc, STRINGS[DEFAULT_LANG])
    text = table.get(key, STRINGS[DEFAULT_LANG].get(key, key))
    return text.format(**kwargs) if kwargs else text


def lang_pref_path(home_dir=None):
    # type: (object) -> str
    base = str(home_dir) if home_dir else os.path.expanduser("~")
    return os.path.join(base, ".config", "apt-repo-guard", "ui-lang")


def load_saved_lang(home_dir=None):
    # type: (object) -> str
    """Always defaults to English ('en') unless the user explicitly saved a language choice."""
    path = lang_pref_path(home_dir=home_dir)
    if os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                return normalize_lang(fh.read().strip())
        except OSError:
            pass
    return DEFAULT_LANG


def save_lang(lang, home_dir=None):
    # type: (str, object) -> str
    code = normalize_lang(lang)
    path = lang_pref_path(home_dir=home_dir)
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(code + "\n")
    except OSError:
        pass
    return code


def render_menu_desktop_entry(version, exec_cmd="/usr/local/bin/apt-repo-guard gui"):
    # type: (str, str) -> str
    """Standard FreeDesktop Applications Menu .desktop entry with English (default), Russian, and Armenian."""
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Version=1.0\n"
        "Name=APT Repo Guard\n"
        "Name[ru]=APT Repo Guard — Репозитории и обновления\n"
        "Name[hy]=APT Repo Guard — Պահոցներ և թարմացումներ\n"
        "GenericName=Linux Repository & Update Manager\n"
        "GenericName[ru]=Менеджер репозиториев и обновлений Linux\n"
        "GenericName[hy]=Linux պահոցների և թարմացումների կառավարիչ\n"
        "Comment=Safely check & repair APT repositories and stop stuck Ubuntu updates (v{ver})\n"
        "Comment[ru]=Безопасная проверка и ремонт репозиториев APT и отключение зависающих обновлений Ubuntu (v{ver})\n"
        "Comment[hy]=APT պահոցների անվտանգ ստուգում, վերականգնում և Ubuntu-ի կախվող թարմացումների անջատում (v{ver})\n"
        "Exec={exec_cmd}\n"
        "Icon=system-software-update\n"
        "Terminal=false\n"
        "Categories=System;Settings;\n"
        "StartupNotify=true\n"
    ).format(ver=version, exec_cmd=exec_cmd)
