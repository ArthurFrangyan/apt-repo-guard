"""Trilingual (English default, Russian, Armenian) UI strings & desktop metadata for armath-repo-guard.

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
        "app_title": "Armath Repo Guard",
        "app_subtitle": "Safe APT repository repair & Ubuntu shutdown-update guard",
        "lang_label": "Language:",
        "status_heading": "System Status",
        "lbl_system": "System",
        "lbl_cli": "Installed CLI",
        "lbl_autoupdate": "Ubuntu Auto-Updates",
        "lbl_backup": "Original Backup",
        "val_not_installed": "Not installed",
        "val_installed_v": "Installed (v{ver})",
        "val_outdated_v": "Installed v{old} -> v{new} available",
        "val_legacy": "Old /opt install -> v{new} available",
        "val_auto_active": "Active (can stall Ubuntu shutdown)",
        "val_auto_off": "Blocked (safe)",
        "val_auto_na": "Untouched (non-Ubuntu)",
        "val_backup_sealed": "Protected (ready to restore anytime)",
        "val_backup_none": "Will be saved before any change",
        "btn_apply": "Fix Repositories & Stop Stuck Updates",
        "btn_install": "Install App & Command (v{ver})",
        "btn_update": "Update App & Command (v{ver})",
        "btn_diagnose": "Check System (Safe, Read-Only)",
        "btn_restore": "Restore Original Backup",
        "btn_uninstall": "Uninstall",
        "btn_refresh": "Refresh",
        "details_title": "Technical Details / Log",
        "ready_hint": "Choose an action above. Your original files are always backed up first.",
        "working": "Working... please wait.",
        "done_ok": "Done! Action completed successfully.",
        "done_err": "Finished with an error. Open Technical Details below for info.",
        "auth_cancelled": "Cancelled — administrator password dialog was closed. Nothing was changed.",
        "confirm_apply_title": "Apply Safe Repairs?",
        "confirm_apply_msg": "Check mirrors live, repair broken links, and block stuck Ubuntu shutdown updates?\nYour original settings are saved in an immutable backup first.",
        "confirm_restore_title": "Restore Original Backup?",
        "confirm_restore_msg": "Restore your computer's exact original APT & update settings from before first install?",
        "confirm_uninstall_title": "Uninstall Armath Repo Guard?",
        "confirm_uninstall_msg": "Restore original settings (if active) and remove Armath Repo Guard from this computer?\nNative Chromium 78 / Chrome 77 are never touched.",
        "btn_yes": "Continue",
        "btn_cancel": "Cancel",
    },
    "ru": {
        "app_title": "Armath Repo Guard",
        "app_subtitle": "Безопасный ремонт репозиториев APT и защита от зависающих обновлений Ubuntu",
        "lang_label": "Язык:",
        "status_heading": "Состояние системы",
        "lbl_system": "Система",
        "lbl_cli": "Команда в системе",
        "lbl_autoupdate": "Автообновления Ubuntu",
        "lbl_backup": "Исходная копия",
        "val_not_installed": "Не установлено",
        "val_installed_v": "Установлено (v{ver})",
        "val_outdated_v": "Установлена v{old} -> доступна v{new}",
        "val_legacy": "Старая установка /opt -> доступна v{new}",
        "val_auto_active": "Включены (могут зависать при выключении)",
        "val_auto_off": "Отключены (безопасно)",
        "val_auto_na": "Не изменяются (не Ubuntu)",
        "val_backup_sealed": "Сохранена (можно вернуть в любой момент)",
        "val_backup_none": "Будет создана перед изменениями",
        "btn_apply": "Исправить репозитории и отключить зависающие обновления",
        "btn_install": "Установить программу и команду (v{ver})",
        "btn_update": "Обновить программу и команду (v{ver})",
        "btn_diagnose": "Проверить систему (безопасно, только чтение)",
        "btn_restore": "Восстановить исходную копию",
        "btn_uninstall": "Удалить",
        "btn_refresh": "Обновить",
        "details_title": "Технические подробности / Журнал",
        "ready_hint": "Выберите действие выше. Исходные файлы всегда сохраняются перед изменениями.",
        "working": "Выполняется... пожалуйста, подождите.",
        "done_ok": "Готово! Операция успешно завершена.",
        "done_err": "Завершено с ошибкой. Откройте «Технические подробности» ниже.",
        "auth_cancelled": "Отменено — окно ввода пароля закрыто. Ничего не изменено.",
        "confirm_apply_title": "Применить исправления?",
        "confirm_apply_msg": "Проверить зеркала, исправить нерабочие ссылки и отключить зависающие обновления Ubuntu?\nИсходные настройки сначала будут сохранены в резервную копию.",
        "confirm_restore_title": "Восстановить исходные настройки?",
        "confirm_restore_msg": "Вернуть точные исходные настройки APT и обновлений, которые были до установки?",
        "confirm_uninstall_title": "Удалить Armath Repo Guard?",
        "confirm_uninstall_msg": "Восстановить исходные настройки (если активны) и удалить Armath Repo Guard с этого компьютера?\nВстроенные Chromium 78 / Chrome 77 не затрагиваются.",
        "btn_yes": "Продолжить",
        "btn_cancel": "Отмена",
    },
    "hy": {
        "app_title": "Armath Repo Guard",
        "app_subtitle": "APT պահոցների անվտանգ վերականգնում և Ubuntu-ի կախվող թարմացումների արգելափակում",
        "lang_label": "Լեզու՝",
        "status_heading": "Համակարգի վիճակը",
        "lbl_system": "Համակարգ",
        "lbl_cli": "Տեղադրված հրաման",
        "lbl_autoupdate": "Ubuntu ավտոթարմացում",
        "lbl_backup": "Սկզբնական պահուստ",
        "val_not_installed": "Տեղադրված չէ",
        "val_installed_v": "Տեղադրված է (v{ver})",
        "val_outdated_v": "Տեղադրված է v{old} -> հասանելի է v{new}",
        "val_legacy": "Հին /opt տեղադրում -> հասանելի է v{new}",
        "val_auto_active": "Ակտիվ է (կարող է կախվել անջատելիս)",
        "val_auto_off": "Անջատված է (անվտանգ)",
        "val_auto_na": "Անփոփոխ (Ubuntu չէ)",
        "val_backup_sealed": "Պահպանված է (ցանկացած պահի վերականգնելի)",
        "val_backup_none": "Կպահպանվի առաջին փոփոխությունից առաջ",
        "btn_apply": "Ուղղել պահոցները և անջատել կախվող թարմացումները",
        "btn_install": "Տեղադրել ծրագիրը և հրամանը (v{ver})",
        "btn_update": "Թարմացնել ծրագիրը և հրամանը (v{ver})",
        "btn_diagnose": "Ստուգել համակարգը (անվտանգ, միայն ընթերցում)",
        "btn_restore": "Վերականգնել սկզբնական պահուստը",
        "btn_uninstall": "Հեռացնել",
        "btn_refresh": "Թարմացնել",
        "details_title": "Տեխնիկական մանրամասներ / Գրանցամատյան",
        "ready_hint": "Ընտրեք գործողություն վերևում։ Սկզբնական ֆայլերը միշտ նախապես պահուստավորվում են։",
        "working": "Կատարվում է... խնդրում ենք սպասել։",
        "done_ok": "Պատրաստ է։ Գործողությունը հաջողությամբ ավարտվեց։",
        "done_err": "Ավարտվեց սխալով։ Բացեք «Տեխնիկական մանրամասներ» բաժինը։",
        "auth_cancelled": "Չեղարկվեց — գաղտնաբառի պատուհանը փակվեց։ Ոչինչ չի փոխվել։",
        "confirm_apply_title": "Կիրառե՞լ անվտանգ ուղղումները",
        "confirm_apply_msg": "Ստուգել պահոցները, ուղղել չաշխատող հղումները և անջատել Ubuntu-ի կախվող թարմացումնե՞րը։\nՍկզբնական կարգավորումները նախ պահպանվում են անձեռնմխելի պահուստում։",
        "confirm_restore_title": "Վերականգնե՞լ սկզբնական պահուստը",
        "confirm_restore_msg": "Վերադարձնե՞լ համակարգչի APT և թարմացումների սկզբնական կարգավորումները։",
        "confirm_uninstall_title": "Հեռացնե՞լ Armath Repo Guard-ը",
        "confirm_uninstall_msg": "Վերականգնել սկզբնական կարգավորումները (եթե ակտիվ են) և հեռացնել Armath Repo Guard-ը՞։\nՏեղադրված Chromium 78 / Chrome 77 բրաուզերները չեն վնասվի։",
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
    return os.path.join(base, ".config", "armath-repo-guard", "ui-lang")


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


def render_menu_desktop_entry(version, exec_cmd="/usr/local/bin/armath-repo-guard gui"):
    # type: (str, str) -> str
    """Standard FreeDesktop Applications Menu .desktop entry with English (default), Russian, and Armenian."""
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Version=1.0\n"
        "Name=Armath Repo Guard\n"
        "Name[ru]=Armath Repo Guard — Репозитории и обновления\n"
        "Name[hy]=Armath Repo Guard — Պահոցներ և թարմացումներ\n"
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
