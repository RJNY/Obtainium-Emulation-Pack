"""Shared constants for Obtainium Emulation Pack scripts."""

from pathlib import Path
from typing import Any, NamedTuple

REPO_ROOT = Path(__file__).resolve().parent.parent
APPS_DIR = REPO_ROOT / "src" / "apps"
SETTINGS_FILE = REPO_ROOT / "src" / "settings.json"
PACK_JSON = REPO_ROOT / "obtainium-emulation-pack-latest.json"

REDIRECT_URL = "https://apps.obtainium.imranr.dev/redirect"
OBTAINIUM_SCHEME = "obtainium://app/"
OBTAINIUM_LINK_FIELDS = [
    "id",
    "url",
    "author",
    "name",
    "otherAssetUrls",
    "apkUrls",
    "preferredApkIndex",
    "additionalSettings",
    "categories",
    "overrideSource",
    "allowIdChange",
]

# Obtainium fills missing settings with its form defaults on import (App.fromJson, since v1.0.0),
# and reads each of these as false/empty when absent, so a deep link may drop them at that value.
LINK_OMITTABLE_SETTINGS = frozenset(
    {
        "allowInsecure",
        "appAuthor",
        "appName",
        "customLinkFilterRegex",
        "exemptFromBackgroundUpdates",
        "filterByLinkText",
        "filterReleaseNotesByRegEx",
        "filterReleaseTitlesByRegEx",
        "includePrereleases",
        "includeZips",
        "intermediateLink",
        "invertAPKFilter",
        "matchGroupToUse",
        "matchLinksOutsideATags",
        "refreshBeforeDownload",
        "reverseSort",
        "shizukuPretendToBeGooglePlay",
        "skipSort",
        "skipUpdateNotifications",
        "sortByLastLinkSegment",
        "trackOnly",
        "useLatestAssetDateAsReleaseDate",
        "verifyLatestTag",
        "versionExtractWholePage",
        "zippedApkFilterRegEx",
    }
)
LINK_OMITTABLE_VALUES = (False, "", [])

GITHUB_NOREPLY_SUFFIX = "@users.noreply.github.com"

PICKS_CATEGORY = "* RJNY's Essentials"

CATEGORIES = [
    "Emulator",
    "Frontend",
    "Launchers",
    "PC Emulation",
    "Streaming",
    "Track Only",
    "Utilities",
    PICKS_CATEGORY,
]

APP_KEY_ORDER = [
    "id",
    "url",
    "author",
    "name",
    "preferredApkIndex",
    "additionalSettings",
    "categories",
    "allowIdChange",
    "overrideSource",
    "meta",
]

# Omitted from src/apps/*.json when equal, restored at export. Obtainium reads a missing preferredApkIndex as -1.
APP_FIELD_DEFAULTS: dict[str, Any] = {
    "preferredApkIndex": 0,
    "allowIdChange": False,
}

# Valid overrideSource values (runtime type names from Obtainium)
VALID_SOURCES = {
    "GitHub",
    "GitLab",
    "Codeberg",
    "FDroid",
    "FDroidRepo",
    "IzzyOnDroid",
    "SourceHut",
    "APKPure",
    "Aptoide",
    "Uptodown",
    "HuaweiAppGallery",
    "Tencent",
    "VivoAppStore",
    "RuStore",
    "Farsroid",
    "CoolApk",
    "RockMods",
    "LiteAPKs",
    "Jenkins",
    "APKMirror",
    "TelegramApp",
    "NeutronCode",
    "SourceForge",
    "DirectAPKLink",
    "HTML",
}

# URL host-to-source mapping for auto-detection
SOURCE_HOST_MAP = {
    "github.com": "GitHub",
    "gitlab.com": "GitLab",
    "codeberg.org": "Codeberg",
    "f-droid.org": "FDroid",
    "android.izzysoft.de": "IzzyOnDroid",
    "git.sr.ht": "SourceHut",
    "apkpure.net": "APKPure",
    "aptoide.com": "Aptoide",
    "uptodown.com": "Uptodown",
    "appgallery.huawei.com": "HuaweiAppGallery",
    "sj.qq.com": "Tencent",
    "h5.appstore.vivo.com.cn": "VivoAppStore",
    "rustore.ru": "RuStore",
    "farsroid.com": "Farsroid",
    "coolapk.com": "CoolApk",
    "rockmods.net": "RockMods",
    "liteapks.com": "LiteAPKs",
    "apkmirror.com": "APKMirror",
    "telegram.org": "TelegramApp",
    "neutroncode.com": "NeutronCode",
    "sourceforge.net": "SourceForge",
}

# Deprecated keys still accepted for backward compatibility.
# Obtainium auto-migrates these on load (see appJSONCompatibilityModifiers
# in lib/providers/source_provider.dart). New configs should use the
# replacement key instead.
DEPRECATED_SETTINGS_KEYS: dict[str, str] = {
    "dontSortReleasesList": "sortMethodChoice",
    "supportFixedAPKURL": "defaultPseudoVersioningMethod",
    "sortByFileNamesNotLinks": "sortByLastLinkSegment",
}


# Obtainium additionalSettings schema: single source of truth for key metadata
# (default value, applicable sources, regex flag). Derived from Obtainium source
# code (lib/app_sources/*.dart). Dict insertion order defines canonical key
# ordering used by normalize-json.py and export hydration.

ALL_SOURCES = frozenset(VALID_SOURCES)

_GITHUB_LIKE = frozenset({"GitHub", "Codeberg"})

# Honestly identify as Obtainium, never as a browser. Do not carelessly change this!
USER_AGENT = "Obtainium/1.0"

_DEFAULT_USER_AGENT_HEADER = [{"requestHeader": f"User-Agent: {USER_AGENT}"}]

# Substrings that mark a User-Agent as browser-spoofing. Matched case-insensitively.
BROWSER_USER_AGENT_MARKERS = (
    "Mozilla/",
    "AppleWebKit/",
    "Chrome/",
    "Safari/",
    "Gecko/",
    "Edg/",
    "Opera/",
)


class SettingDef(NamedTuple):
    default: Any
    sources: frozenset[str]
    is_regex: bool = False


# fmt: off
SETTINGS_SCHEMA: dict[str, SettingDef] = {
    "includePrereleases":               SettingDef(False,  _GITHUB_LIKE),
    "fallbackToOlderReleases":          SettingDef(True,   frozenset({"GitHub", "Codeberg", "GitLab", "SourceHut", "APKPure", "APKMirror"})),
    "filterReleaseTitlesByRegEx":       SettingDef("",     frozenset({"GitHub", "Codeberg", "APKMirror"}), is_regex=True),
    "filterReleaseNotesByRegEx":        SettingDef("",     _GITHUB_LIKE, is_regex=True),
    "verifyLatestTag":                  SettingDef(False,  _GITHUB_LIKE),
    "sortMethodChoice":                 SettingDef("date", _GITHUB_LIKE),
    "useLatestAssetDateAsReleaseDate":  SettingDef(False,  _GITHUB_LIKE),
    "releaseTitleAsVersion":            SettingDef(False,  _GITHUB_LIKE),
    "github-creds":                     SettingDef("",     frozenset({"GitHub"})),
    "GHReqPrefix":                      SettingDef("",     frozenset({"GitHub"})),

    "gitlab-creds":                     SettingDef("",     frozenset({"GitLab"})),

    "filterVersionsByRegEx":            SettingDef("",     frozenset({"FDroid", "IzzyOnDroid"}), is_regex=True),
    "trySelectingSuggestedVersionCode": SettingDef(True,   frozenset({"FDroid", "IzzyOnDroid", "FDroidRepo"})),
    "autoSelectHighestVersionCode":     SettingDef(False,  frozenset({"FDroid", "IzzyOnDroid"})),

    "appIdOrName":                      SettingDef("",     frozenset({"FDroidRepo"})),
    "pickHighestVersionCode":           SettingDef(False,  frozenset({"FDroidRepo"})),

    "stayOneVersionBehind":             SettingDef(False,  frozenset({"APKPure"})),
    "useFirstApkOfVersion":             SettingDef(True,   frozenset({"APKPure", "Farsroid"})),

    "intermediateLink":                 SettingDef([],     frozenset({"HTML"})),
    "customLinkFilterRegex":            SettingDef("",     frozenset({"HTML"}), is_regex=True),
    "filterByLinkText":                 SettingDef(False,  frozenset({"HTML"})),
    "matchLinksOutsideATags":           SettingDef(False,  frozenset({"HTML"})),
    "skipSort":                         SettingDef(False,  frozenset({"HTML"})),
    "reverseSort":                      SettingDef(False,  frozenset({"HTML"})),
    "sortByLastLinkSegment":            SettingDef(False,  frozenset({"HTML"})),
    "versionExtractWholePage":          SettingDef(False,  frozenset({"HTML"})),

    "requestHeader":                    SettingDef(_DEFAULT_USER_AGENT_HEADER, frozenset({"HTML", "DirectAPKLink"})),
    "defaultPseudoVersioningMethod":    SettingDef("partialAPKHash", frozenset({"HTML", "DirectAPKLink"})),

    "trackOnly":                        SettingDef(False,  ALL_SOURCES),
    "versionExtractionRegEx":           SettingDef("",     ALL_SOURCES, is_regex=True),
    "matchGroupToUse":                  SettingDef("",     ALL_SOURCES),
    "versionDetection":                 SettingDef(True,   ALL_SOURCES),
    "releaseDateAsVersion":             SettingDef(False,  ALL_SOURCES),
    "useVersionCodeAsOSVersion":        SettingDef(False,  ALL_SOURCES),
    "apkFilterRegEx":                   SettingDef("",     ALL_SOURCES, is_regex=True),
    "invertAPKFilter":                  SettingDef(False,  ALL_SOURCES),
    "autoApkFilterByArch":              SettingDef(True,   ALL_SOURCES),
    "appName":                          SettingDef("",     ALL_SOURCES),
    "appAuthor":                        SettingDef("",     ALL_SOURCES),
    "shizukuPretendToBeGooglePlay":     SettingDef(False,  ALL_SOURCES),
    "allowInsecure":                    SettingDef(False,  ALL_SOURCES),
    "exemptFromBackgroundUpdates":      SettingDef(False,  ALL_SOURCES),
    "skipUpdateNotifications":          SettingDef(False,  ALL_SOURCES),
    "about":                            SettingDef("",     ALL_SOURCES),
    "refreshBeforeDownload":            SettingDef(False,  ALL_SOURCES),
    "includeZips":                      SettingDef(False,  ALL_SOURCES),
    "zippedApkFilterRegEx":             SettingDef("",     ALL_SOURCES, is_regex=True),
}
# fmt: on

COMMON_SETTINGS_KEYS: set[str] = {key for key, s in SETTINGS_SCHEMA.items() if s.sources == ALL_SOURCES}

SOURCE_SPECIFIC_KEYS: dict[str, set[str]] = {}
for _source in VALID_SOURCES:
    _keys = {key for key, s in SETTINGS_SCHEMA.items() if _source in s.sources and s.sources != ALL_SOURCES}
    if _keys:
        SOURCE_SPECIFIC_KEYS[_source] = _keys

REGEX_SETTINGS_KEYS: set[str] = {key for key, s in SETTINGS_SCHEMA.items() if s.is_regex}
