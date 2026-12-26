"""Windows' own protections: Defender, the firewall, the administrator question, the updates.

This looks at settings. It is not a scan for viruses. What Windows does not say stays None, and is
neither good nor bad.
"""
from __future__ import annotations

import winreg
from datetime import date
from typing import NamedTuple

from .lang import N, pack
from .store import now_ms
from .system import as_list, powershell, registry_value

_FIREWALL = r"SYSTEM\CurrentControlSet\Services\SharedAccess\Parameters\FirewallPolicy"
_FIREWALL_BY_POLICY = r"SOFTWARE\Policies\Microsoft\WindowsFirewall"
_FIREWALL_PROFILES = {
    "domain": "DomainProfile",
    "private": "StandardProfile",
    "public": "PublicProfile",
}
_POLICIES = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System"
_TERMINAL_SERVER = r"SYSTEM\CurrentControlSet\Control\Terminal Server"
_VERSION = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion"
_RESTART = r"SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired"
_FIRST_WINDOWS_11 = 22000  # the build

DEFINITIONS_ARE_OLD = 7  # days
NEVER = 10_000  # days; Windows answers with a huge number when there are no definitions at all
UPDATES_ARE_OLD = 45  # days


class Check(NamedTuple):
    key: str
    is_bad: bool | None  # None: Windows did not say
    severity: str
    title: str
    detail: str
    evidence: dict


# -- reading -------------------------------------------------------------------


def read() -> dict:
    """What Windows says about its protections now, with cpu_seconds: what it cost to ask."""
    facts = powershell("security")
    build = registry_value(_VERSION, "CurrentBuild") or "0"
    uac = registry_value(_POLICIES, "EnableLUA")
    no_remote_desktop = registry_value(_TERMINAL_SERVER, "fDenyTSConnections")
    return facts | {
        "antivirus": as_list(facts.get("antivirus")),
        "disks": as_list(facts.get("disks")),
        "firewall": {name: _firewall(key) for name, key in _FIREWALL_PROFILES.items()},
        "uac": None if uac is None else bool(uac),
        "remote_desktop": None if no_remote_desktop is None else not no_remote_desktop,
        "windows": {
            "release": registry_value(_VERSION, "DisplayVersion"),
            "build": f"{build}.{registry_value(_VERSION, 'UBR')}",
            "major": 11 if int(build) >= _FIRST_WINDOWS_11 else 10,
        },
        "restart_pending": _exists(_RESTART),
        "ts": now_ms(),
    }


def _firewall(profile: str) -> bool | None:
    """Is the firewall on in one kind of network? The policy of an organisation comes first."""
    for path in (_FIREWALL_BY_POLICY, _FIREWALL):
        is_on = registry_value(rf"{path}\{profile}", "EnableFirewall")
        if is_on is not None:
            return bool(is_on)
    return None


def _exists(path: str) -> bool:
    """Windows Update says that it waits for a restart by the name of a key, without a value."""
    access = winreg.KEY_READ | winreg.KEY_WOW64_64KEY
    try:
        winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path, 0, access).Close()
    except OSError:
        return False
    return True


# -- judging -------------------------------------------------------------------


def judge(facts: dict) -> list[Check]:
    """Every protection that was looked at, and whether something is wrong with it."""
    others = _other_products(facts)
    defender = facts.get("defender") or {}
    checks = [] if "error" in defender else _defender(defender, bool(others))
    checks += _firewall_checks(facts["firewall"], others)
    uac = facts["uac"]
    checks += [
        Check(
            "uac",
            None if uac is None else not uac,
            "critical",
            N("The administrator question (UAC) is off"),
            N("A program can become administrator without asking."),
            {},
        ),
        Check(
            "rdp",
            facts["remote_desktop"],
            "warning",
            N("Remote desktop is open"),
            N(
                "The PC accepts connections from the network. If this is not used, it is better off."
            ),
            {},
        ),
    ]
    updates = facts.get("updates") or {}
    if updates.get("last_on"):
        checks.append(_updates(updates, facts["windows"]["major"]))
    return checks


def _other_products(facts: dict) -> list[str]:
    """Security products that are registered in Windows beside Defender.

    Being registered does not say that a product is on, or which protections it has.
    """
    names = facts.get("antivirus")
    if not isinstance(names, list):
        return []
    return [name for name in names if isinstance(name, str) and "Defender" not in name]


def _is_any_off(*states: bool | None) -> bool | None:
    if False in states:
        return True
    return None if None in states else False


def _defender(defender: dict, has_other_product: bool) -> list[Check]:
    """Defender steps aside when another product is registered, and that is not a problem."""
    age = defender.get("signature_age_days")
    is_old = None if age is None else DEFINITIONS_ARE_OLD < age < NEVER
    tamper = defender.get("tamper")
    return [
        Check(
            "defender",
            False
            if has_other_product
            else _is_any_off(defender.get("on"), defender.get("realtime")),
            "critical",
            N("Defender's real-time protection is off"),
            N("Files are not checked when they are opened. Windows Security can turn it on."),
            {"state": defender},
        ),
        Check(
            "signatures",
            False if has_other_product else is_old,
            "warning",
            N("Defender's threat definitions are old"),
            pack("They are {0} days old.", age),
            {"days": age},
        ),
        Check(
            "tamper",
            None if tamper is None else not tamper,
            "warning",
            N("Defender's protection against changes of its settings is off"),
            N("A program can turn Defender off without any question."),
            {},
        ),
    ]


def _firewall_checks(profiles: dict[str, bool | None], others: list[str]) -> list[Check]:
    """Two checks of which one can be true: nobody else is there, or another product is.

    A security suite often turns the Windows firewall off and brings its own. Whether it did is
    not known here, so with another product the finding is calmer, and not gone.
    """
    off = [name for name, is_on in profiles.items() if is_on is False]
    is_off = _is_any_off(*profiles.values())
    names = ", ".join(off)
    return [
        Check(
            "firewall",
            is_off and not others,
            "critical",
            N("The firewall is off"),
            pack("The profiles that are off: {0}.", names),
            {"profiles": off},
        ),
        Check(
            "firewall_of_windows",
            is_off and bool(others),
            "warning",
            N("The Windows firewall is off"),
            pack(
                "The profiles that are off: {0}. Another security product is registered in Windows:"
                " {1}. It may be managing the firewall instead, and its own window can tell.",
                names,
                ", ".join(others),
            ),
            {"profiles": off},
        ),
    ]


def _updates(updates: dict, windows: int) -> Check:
    days = (date.today() - date.fromisoformat(updates["last_on"])).days
    last = pack(
        "The last one, {0}, was installed on {1}.",
        updates["last"],
        updates["last_on"],
    )
    support = ""
    if windows == 10:
        support = N(
            "Regular support for Windows 10 ended on 14 October 2025, and since then security updates"
            " reach only a PC that is signed up for the extended updates."
        )
    return Check(
        "updates",
        days > UPDATES_ARE_OLD,
        "warning",
        pack("No Windows update was installed for {0} days", days),
        pack("{0} {1}", last, support),
        {"days": days, **updates},
    )
