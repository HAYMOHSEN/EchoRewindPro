"""Checks the Store listing text against Partner Center limits and Jotech's listing rules.

* field length limits (description 10,000; features 20 x 200; captions 200; short title 50;
  search terms 7 x 30 characters and 21 words in total; what's new 1,500),
* the description is prose (no bullet lists - Partner Center rejected feature lists there),
* no third-party brand or product names (earlier submissions were blocked for naming brands),
* every language has the same set of files and the same number of features/captions.
Usage: python tools/store_check.py <StoreListing-dir>
"""
import re
import sys
from pathlib import Path

LIMITS = {"01_ProductName.txt": 256, "02_ShortTitle.txt": 50, "03_ShortDescription.txt": 1000,
          "04_Description.txt": 10000, "06_WhatsNew.txt": 1500, "09_SystemRequirements.txt": 400,
          "10_CopyrightAndTrademark.txt": 200, "11_AdditionalLicenseTerms.txt": 10000, "12_DevelopedBy.txt": 255,
          "13_PromotionalText.txt": 1000, "14_Accessibility.txt": 2000}
BRANDS = ["zoom", "teams", "skype", "google", "meet", "youtube", "netflix", "spotify", "discord", "whatsapp",
          "slack", "webex", "android", "iphone", "ipad", "apple", "mac", "nvidia", "shadowplay", "openai", "whisper",
          "chatgpt", "gpt", "realtek", "dolby", "bluetooth", "qt ", "python", "onnx", "sherpa", "silero",
          "facebook", "instagram", "tiktok", "telegram", "zoom.", "otter", "copilot", "cortana", "word ", "excel",
          "powerpoint", "outlook", "notion", "yandex", "alexa", "siri"]
ALLOWED = ["microsoft store", "windows"]


def words_in(text: str):
    return re.findall(r"[a-z0-9.]+", text.lower())


def main(root: Path) -> int:
    problems = []
    langs = sorted(p for p in root.iterdir() if p.is_dir() and re.match(r"[a-z]{2}-[A-Z]{2}", p.name))
    sets = {}
    for lang in langs:
        files = {f.name: f.read_text(encoding="utf-8").strip() for f in sorted(lang.glob("*.txt"))}
        sets[lang.name] = files
        for name, text in files.items():
            lim = LIMITS.get(name)
            if lim and len(text) > lim:
                problems.append(f"{lang.name}/{name}: {len(text)} > {lim} characters")
            low = " " + text.lower() + " "
            for b in BRANDS:
                pattern = r"(?<![a-z])" + re.escape(b.strip()) + r"(?![a-z])"
                if re.search(pattern, low):
                    problems.append(f"{lang.name}/{name}: brand word '{b.strip()}'")
        feats = files.get("05_ProductFeatures.txt", "").splitlines()
        if not 1 <= len(feats) <= 20 or any(len(f) > 200 for f in feats):
            problems.append(f"{lang.name}: product features must be 1-20 lines of <= 200 characters")
        caps = [c for c in files.get("08_ScreenshotCaptions.txt", "").splitlines() if c.strip()]
        if any(len(c) > 200 for c in caps):
            problems.append(f"{lang.name}: a screenshot caption is longer than 200 characters")
        terms = [t for t in files.get("07_SearchTerms.txt", "").splitlines() if t.strip()]
        if len(terms) > 7 or any(len(t) > 30 for t in terms) or sum(len(t.split()) for t in terms) > 21:
            problems.append(f"{lang.name}: search terms exceed 7 terms / 30 chars / 21 words")
        desc = files.get("04_Description.txt", "")
        if re.search(r"^\s*([-*•●]|\d+[.)])\s", desc, re.M):
            problems.append(f"{lang.name}: description contains a list (Partner Center wants prose)")
        print(f"{lang.name}: description {len(desc)} chars, {len(feats)} features, {len(caps)} captions, "
              f"{len(terms)} search terms")
    names = [set(v) for v in sets.values()]
    if names and any(n != names[0] for n in names):
        problems.append("languages do not have the same files")
    counts = {k: (len(v.get("05_ProductFeatures.txt", "").splitlines()),
                  len(v.get("08_ScreenshotCaptions.txt", "").splitlines())) for k, v in sets.items()}
    if len(set(counts.values())) > 1:
        problems.append(f"feature/caption counts differ between languages: {counts}")
    for p in problems:
        print("PROBLEM:", p)
    print("RESULT:", "PASS" if not problems else "FAIL")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
