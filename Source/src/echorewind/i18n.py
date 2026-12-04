"""English and Arabic interface text.

``t(key, **values)`` returns the string in the current language. Arabic switches the whole
interface to right-to-left. Keys missing in Arabic fall back to English (a test checks
that none are missing).
"""

from __future__ import annotations

import locale
import os

_LANG = "en"

S: dict[str, tuple[str, str]] = {
    # ---------------------------------------------------------------- app & navigation
    "app.tagline": ("Rewind anything your PC just played", "أعِد أيّ صوت شغّله جهازك للتوّ"),
    "nav.home": ("Listen", "الاستماع"),
    "nav.moments": ("Saved moments", "اللحظات المحفوظة"),
    "nav.settings": ("Settings", "الإعدادات"),
    "nav.about": ("Help & about", "المساعدة وحول التطبيق"),

    # ---------------------------------------------------------------- capture status
    "status.listening": ("Listening", "يستمع الآن"),
    "status.paused": ("Paused", "متوقف مؤقتًا"),
    "status.starting": ("Starting…", "جارٍ البدء…"),
    "status.reconnecting": ("Reconnecting…", "جارٍ إعادة الاتصال…"),
    "status.unavailable": ("No sound device", "لا يوجد جهاز صوت"),
    "status.stopped": ("Stopped", "متوقف"),
    "status.pause": ("Pause listening", "إيقاف الاستماع مؤقتًا"),
    "status.resume": ("Resume listening", "استئناف الاستماع"),
    "status.device_default": ("Following the Windows default output", "يتبع جهاز الإخراج الافتراضي في Windows"),
    "status.unavailable_detail": ("EchoRewind can't hear your PC's sound right now. Check that speakers or headphones are connected; it will keep trying automatically.",
                                  "لا يستطيع EchoRewind التقاط صوت جهازك الآن. تأكد من توصيل السماعات، وسيواصل المحاولة تلقائيًا."),

    # ---------------------------------------------------------------- home
    "home.title": ("Rewind anything you just heard", "أعِد سماع أيّ شيء فاتك"),
    "home.subtitle": ("EchoRewind keeps the last {minutes} of your PC's sound in memory. Press {hotkey} from any app.",
                      "يحتفظ EchoRewind بآخر {minutes} من صوت جهازك في الذاكرة. اضغط {hotkey} من أيّ تطبيق."),
    "home.subtitle_nohotkey": ("EchoRewind keeps the last {minutes} of your PC's sound in memory.",
                               "يحتفظ EchoRewind بآخر {minutes} من صوت جهازك في الذاكرة."),
    "home.rewind": ("Rewind", "ترجيع"),
    "home.replay": ("Replay last {seconds}", "إعادة آخر {seconds}"),
    "home.transcribe": ("Read last {seconds}", "قراءة آخر {seconds}"),
    "home.live": ("Live sound", "الصوت المباشر"),
    "home.now": ("now", "الآن"),
    "home.ago": ("{n} s ago", "قبل {n} ث"),
    "home.in_memory": ("In memory", "في الذاكرة"),
    "home.memory_use": ("Memory used", "الذاكرة المستخدمة"),
    "home.on_disk": ("Saved to disk", "محفوظ على القرص"),
    "home.nothing": ("Nothing", "لا شيء"),
    "home.privacy_title": ("Private by design", "الخصوصية أولًا"),
    "home.privacy_body": ("Audio stays in memory and is overwritten continuously. Nothing is written to disk unless you save or export it.",
                          "يبقى الصوت في الذاكرة ويُستبدَل باستمرار. لا يُكتب شيء على القرص إلا إذا حفظته أو صدّرته بنفسك."),
    "home.engine_title": ("Offline transcription", "التفريغ النصي دون إنترنت"),
    "home.engine_ready": ("Ready · {quality}", "جاهز · {quality}"),
    "home.engine_sleeping": ("Sleeping to save memory · {quality}", "في وضع السكون لتوفير الذاكرة · {quality}"),
    "home.engine_busy": ("Working… · {quality}", "يعمل… · {quality}"),
    "home.engine_missing": ("Speech models are missing — reinstall the app", "نماذج الكلام مفقودة — أعد تثبيت التطبيق"),
    "home.engine_body": ("Runs on this PC. No account, no internet, no uploads.", "يعمل على هذا الجهاز. بلا حساب ولا إنترنت ولا رفع للملفات."),
    "home.moments_title": ("Saved moments", "اللحظات المحفوظة"),
    "home.moments_count": ("{count} saved", "العدد: {count}"),
    "home.moments_open": ("Open", "فتح"),
    "home.recent": ("Recently saved", "المحفوظة مؤخرًا"),
    "home.recent_empty": ("Moments you save from the Rewind panel appear here.", "تظهر هنا اللحظات التي تحفظها من لوحة الترجيع."),
    "home.waiting": ("Waiting for sound…", "بانتظار الصوت…"),

    # ---------------------------------------------------------------- rewind panel
    "rw.title": ("Rewind", "الترجيع"),
    "rw.captured": ("Captured at {time} · {length} in memory", "التُقط في {time} · {length} في الذاكرة"),
    "rw.refresh": ("Update to now", "تحديث حتى الآن"),
    "rw.close": ("Close (Esc)", "إغلاق (Esc)"),
    "rw.all": ("All", "الكل"),
    "rw.selected": ("Selected {length}", "المحدد {length}"),
    "rw.play": ("Play selection (Space)", "تشغيل التحديد (مسافة)"),
    "rw.pause": ("Pause (Space)", "إيقاف مؤقت (مسافة)"),
    "rw.stop": ("Stop", "إيقاف"),
    "rw.speed": ("Speed", "السرعة"),
    "rw.clarity": ("Clarity boost", "توضيح الصوت"),
    "rw.clarity_tip": ("Levels quiet or muffled voices and trims rumble", "يرفع الأصوات الخافتة أو المكتومة ويزيل الهمهمة"),
    "rw.transcript": ("Transcript", "النص"),
    "rw.transcribe": ("Transcribe", "تفريغ نصي"),
    "rw.transcribe_sel": ("Transcribe selection", "تفريغ التحديد نصيًا"),
    "rw.cancel": ("Cancel", "إلغاء"),
    "rw.translate": ("Translate to English", "ترجمة إلى الإنجليزية"),
    "rw.translate_tip": ("Available with the Accurate model", "متاحة مع النموذج الدقيق"),
    "rw.placeholder": ("Select a part of the timeline and press Transcribe to read what was said.", "حدّد جزءًا من الخط الزمني ثم اضغط «تفريغ نصي» لقراءة ما قيل."),
    "rw.stage.starting": ("Starting the speech engine…", "جارٍ تشغيل محرك الكلام…"),
    "rw.stage.loading": ("Loading the speech model…", "جارٍ تحميل نموذج الكلام…"),
    "rw.stage.preparing": ("Finding speech…", "جارٍ البحث عن الكلام…"),
    "rw.stage.transcribing": ("Transcribing…", "جارٍ التفريغ…"),
    "rw.stage.done": ("Done", "تم"),
    "rw.no_speech": ("No speech was found in the selected part.", "لم يُعثر على كلام في الجزء المحدد."),
    "rw.silence": ("The selected part is silent.", "الجزء المحدد صامت."),
    "rw.repetition": ("Some repeated phrases were shortened (…). Try the Accurate model if the text looks wrong.", "اختُصرت بعض العبارات المكررة (…). جرّب النموذج الدقيق إن بدا النص غير صحيح."),
    "rw.result_meta": ("{language} · {seconds} s of speech · {elapsed} s", "{language} · {seconds} ث من الكلام · {elapsed} ث"),
    "rw.save": ("Save moment", "حفظ اللحظة"),
    "rw.include_audio": ("Include audio", "مع الصوت"),
    "rw.include_audio_tip": ("Also keep the selected audio with this moment (about 2.9 MB per minute)", "الاحتفاظ بالصوت المحدد مع هذه اللحظة أيضًا (نحو 2.9 ميغابايت لكل دقيقة)"),
    "rw.copy": ("Copy text", "نسخ النص"),
    "rw.copy_timed": ("Copy with times", "نسخ مع الأوقات"),
    "rw.export": ("Export", "تصدير"),
    "rw.export_wav": ("Audio (WAV)…", "الصوت (WAV)…"),
    "rw.export_txt": ("Text (TXT)…", "النص (TXT)…"),
    "rw.export_srt": ("Subtitles (SRT)…", "ترجمة مرئية (SRT)…"),
    "rw.replay_note": ("Shaded parts include your own replays, because Windows records everything that plays.", "الأجزاء المظللة تتضمن ما أعدت تشغيله، لأن Windows يلتقط كل ما يُشغَّل."),
    "rw.empty": ("Nothing in memory yet. Play something on your PC, then open Rewind again.", "لا يوجد شيء في الذاكرة بعد. شغّل أيّ صوت على جهازك ثم افتح الترجيع مجددًا."),
    "rw.saved": ("Saved to your moments", "حُفظت في لحظاتك"),
    "rw.copied": ("Copied", "تم النسخ"),
    "rw.exported": ("Exported", "تم التصدير"),
    "rw.nothing_to_save": ("Transcribe first, or tick Include audio to save the sound.", "فرّغ النص أولًا، أو فعّل «مع الصوت» لحفظ الصوت."),
    "rw.default_title": ("Moment at {time}", "لحظة الساعة {time}"),
    "rw.click_to_play": ("Click a line to hear it", "انقر سطرًا لسماعه"),

    # ---------------------------------------------------------------- overlay / tray
    "ov.replaying": ("Replaying the last {seconds}", "إعادة آخر {seconds}"),
    "ov.stop_hint": ("Press {hotkey} again to stop", "اضغط {hotkey} مرة أخرى للإيقاف"),
    "ov.nothing": ("Nothing to replay yet", "لا يوجد ما يُعاد بعد"),
    "ov.paused": ("Listening paused", "توقف الاستماع مؤقتًا"),
    "ov.resumed": ("Listening resumed", "استُؤنف الاستماع"),
    "ov.cleared": ("Memory cleared", "مُسحت الذاكرة"),
    "tray.tooltip": ("EchoRewind Pro — {state}", "EchoRewind Pro — {state}"),
    "tray.open": ("Open EchoRewind Pro", "فتح EchoRewind Pro"),
    "tray.rewind": ("Rewind…", "الترجيع…"),
    "tray.replay": ("Replay last {seconds}", "إعادة آخر {seconds}"),
    "tray.transcribe": ("Read last {seconds}", "قراءة آخر {seconds}"),
    "tray.clear": ("Clear memory now", "مسح الذاكرة الآن"),
    "tray.quit": ("Quit", "إنهاء"),
    "tray.still_running": ("EchoRewind Pro is still listening in the notification area. Right-click the icon for options.",
                           "لا يزال EchoRewind Pro يستمع من منطقة الإشعارات. انقر الأيقونة بزر الماوس الأيمن للخيارات."),

    # ---------------------------------------------------------------- moments page
    "mo.title": ("Saved moments", "اللحظات المحفوظة"),
    "mo.search": ("Search saved moments", "ابحث في اللحظات المحفوظة"),
    "mo.empty_title": ("No saved moments yet", "لا توجد لحظات محفوظة بعد"),
    "mo.empty_body": ("Open Rewind with {hotkey}, transcribe what you missed and press Save moment. Only what you save is kept.",
                      "افتح الترجيع عبر {hotkey}، وفرّغ ما فاتك نصيًا، ثم اضغط «حفظ اللحظة». لا يُحتفظ إلا بما تحفظه."),
    "mo.no_results": ("No moments match “{query}”.", "لا توجد لحظات تطابق «{query}»."),
    "mo.select": ("Select a moment to see it here.", "اختر لحظة لعرضها هنا."),
    "mo.title_label": ("Title", "العنوان"),
    "mo.transcript": ("Transcript", "النص"),
    "mo.timeline": ("Timeline", "الخط الزمني"),
    "mo.saved_at": ("{date} · {length}", "{date} · {length}"),
    "mo.with_audio": ("with audio", "مع الصوت"),
    "mo.autosaved": ("Changes are saved automatically", "تُحفظ التعديلات تلقائيًا"),
    "mo.play_audio": ("Play audio", "تشغيل الصوت"),
    "mo.copy": ("Copy", "نسخ"),
    "mo.export": ("Export", "تصدير"),
    "mo.export_md": ("Markdown (MD)…", "Markdown (MD)…"),
    "mo.delete": ("Delete", "حذف"),
    "mo.deleted": ("Moment deleted", "حُذفت اللحظة"),
    "mo.undo": ("Undo", "تراجع"),
    "mo.count": ("{count} moments", "العدد: {count}"),
    "mo.count_one": ("1 moment", "لحظة واحدة"),

    # ---------------------------------------------------------------- settings
    "set.title": ("Settings", "الإعدادات"),
    "set.general": ("General", "عام"),
    "set.language": ("Language", "اللغة"),
    "set.language_system": ("Same as Windows", "مثل Windows"),
    "set.theme": ("Theme", "المظهر"),
    "set.theme_system": ("Same as Windows", "مثل Windows"),
    "set.theme_light": ("Light", "فاتح"),
    "set.theme_dark": ("Dark", "داكن"),
    "set.startup": ("Start with Windows", "التشغيل مع بدء Windows"),
    "set.startup_desc": ("Start quietly in the notification area when you sign in", "يبدأ بهدوء في منطقة الإشعارات عند تسجيل الدخول"),
    "set.startup_user_off": ("Turned off in Task Manager. Turn it on again under Settings › Apps › Startup.", "أُوقف من إدارة المهام. أعد تشغيله من الإعدادات › التطبيقات › بدء التشغيل."),
    "set.startup_policy": ("Managed by your organisation", "تديره مؤسستك"),
    "set.startup_unavailable": ("Not available in this build", "غير متاح في هذا الإصدار"),
    "set.close_to_tray": ("Keep listening when the window is closed", "متابعة الاستماع عند إغلاق النافذة"),
    "set.close_to_tray_desc": ("Closing the window leaves EchoRewind in the notification area. Use Quit to stop it.", "إغلاق النافذة يُبقي EchoRewind في منطقة الإشعارات. استخدم «إنهاء» لإيقافه."),
    "set.listening": ("Listening", "الاستماع"),
    "set.device": ("Sound to capture", "الصوت المُلتقط"),
    "set.device_desc": ("EchoRewind records what plays through this output", "يلتقط EchoRewind ما يُشغَّل عبر هذا المخرج"),
    "set.device_default": ("Windows default output (recommended)", "مخرج Windows الافتراضي (موصى به)"),
    "set.device_refresh": ("Refresh list", "تحديث القائمة"),
    "set.memory": ("Memory length", "مدة الذاكرة"),
    "set.memory_desc": ("How far back you can rewind. Uses about {mb} MB of memory.", "المدة التي يمكنك الرجوع إليها. تستخدم نحو {mb} ميغابايت من الذاكرة."),
    "set.minutes": ("{n} min", "{n} د"),
    "set.capture_on_start": ("Start listening when EchoRewind opens", "بدء الاستماع عند فتح EchoRewind"),
    "set.clear_on_lock": ("Clear memory when the PC locks or sleeps", "مسح الذاكرة عند قفل الجهاز أو سكونه"),
    "set.clear_on_lock_desc": ("Nobody can rewind what played before you locked your PC", "لا يمكن لأحد إعادة ما شُغّل قبل قفل جهازك"),
    "set.clear_now": ("Clear memory now", "مسح الذاكرة الآن"),
    "set.shortcuts": ("Keyboard shortcuts", "اختصارات لوحة المفاتيح"),
    "set.shortcuts_desc": ("These work from any app. Click a box and press the keys you want.", "تعمل من أيّ تطبيق. انقر المربع واضغط المفاتيح التي تريدها."),
    "set.hk_rewind": ("Open Rewind", "فتح الترجيع"),
    "set.hk_replay": ("Instant replay (default length)", "إعادة فورية (المدة الافتراضية)"),
    "set.hk_transcribe": ("Read what was just said", "قراءة ما قيل للتوّ"),
    "set.hk_pause": ("Pause or resume listening", "إيقاف الاستماع أو استئنافه"),
    "set.hk_none": ("Not set", "غير محدد"),
    "set.hk_placeholder": ("Click, then press keys", "انقر ثم اضغط المفاتيح"),
    "set.hk_clear": ("Remove shortcut", "إزالة الاختصار"),
    "set.hk_ok": ("Active", "يعمل"),
    "set.hk.taken": ("Another app already uses this shortcut", "يستخدم تطبيق آخر هذا الاختصار"),
    "set.hk.no_modifier": ("Add Ctrl, Alt or Win to the shortcut", "أضف Ctrl أو Alt أو Win إلى الاختصار"),
    "set.hk.unsupported_key": ("This key can't be used — try a letter, number or F-key", "لا يمكن استخدام هذا المفتاح — جرّب حرفًا أو رقمًا أو مفتاح F"),
    "set.hk.empty": ("Not set", "غير محدد"),
    "set.hk.duplicate": ("Already used by another action here", "مستخدم لإجراء آخر هنا"),
    "set.hk.unsupported_platform": ("Shortcuts work on Windows", "تعمل الاختصارات على Windows"),
    "set.replay": ("Replay", "الإعادة"),
    "set.default_length": ("Default rewind length", "مدة الترجيع الافتراضية"),
    "set.default_length_desc": ("Used by instant replay, quick transcription and the Rewind panel", "تُستخدم للإعادة الفورية والتفريغ السريع ولوحة الترجيع"),
    "set.default_speed": ("Default replay speed", "سرعة الإعادة الافتراضية"),
    "set.clarity_default": ("Clarity boost on by default", "تفعيل توضيح الصوت افتراضيًا"),
    "set.transcription": ("Transcription", "التفريغ النصي"),
    "set.tr_language": ("Spoken language", "اللغة المنطوقة"),
    "set.tr_quality": ("Model", "النموذج"),
    "set.q_fast": ("Fast", "سريع"),
    "set.q_fast_desc": ("Quick results, good for clear English", "نتائج سريعة، مناسب للإنجليزية الواضحة"),
    "set.q_accurate": ("Accurate", "دقيق"),
    "set.q_accurate_desc": ("Slower, noticeably better for Arabic and accents; can translate to English", "أبطأ، وأفضل بوضوح للعربية واللهجات؛ ويمكنه الترجمة إلى الإنجليزية"),
    "set.translate_default": ("Translate to English by default (Accurate model)", "الترجمة إلى الإنجليزية افتراضيًا (النموذج الدقيق)"),
    "set.keep_loaded": ("Keep the speech engine ready", "إبقاء محرك الكلام جاهزًا"),
    "set.keep_loaded_desc": ("Faster first transcription, but keeps 0.4–1 GB of memory in use. When off, the engine sleeps after 5 idle minutes.",
                             "تفريغ أول أسرع، لكنه يُبقي 0.4–1 غيغابايت من الذاكرة قيد الاستخدام. عند إيقافه يدخل المحرك السكون بعد 5 دقائق من عدم الاستخدام."),
    "set.moments": ("Saved moments", "اللحظات المحفوظة"),
    "set.save_audio_default": ("Include audio when saving a moment", "تضمين الصوت عند حفظ لحظة"),
    "set.data_folder": ("Data folder", "مجلد البيانات"),
    "set.open_folder": ("Open folder", "فتح المجلد"),
    "set.backup_now": ("Back up now", "نسخ احتياطي الآن"),
    "set.backup_failed": ("Backup failed. Check available space and folder permissions.", "تعذّر حفظ النسخة الاحتياطية. تحقق من المساحة المتاحة وأذونات المجلد."),
    "set.backup_done": ("Backup saved", "حُفظت النسخة الاحتياطية"),
    "set.backup_none": ("Nothing to back up yet", "لا يوجد ما يُنسخ بعد"),
    "set.backup_desc": ("A backup is made automatically once a day; the last 5 are kept.", "تُنشأ نسخة احتياطية تلقائيًا مرة يوميًا، ويُحتفظ بآخر 5 نسخ."),
    "set.delete_all": ("Delete all saved moments…", "حذف كل اللحظات المحفوظة…"),
    "set.delete_all_confirm": ("Delete all {count} saved moments, including their audio? This can't be undone.", "حذف كل اللحظات المحفوظة ({count}) مع صوتها؟ لا يمكن التراجع عن ذلك."),
    "set.deleted_all": ("All saved moments were deleted", "حُذفت كل اللحظات المحفوظة"),
    "set.reset": ("Restore default settings", "استعادة الإعدادات الافتراضية"),
    "set.reset_confirm": ("Restore all settings to their defaults? Saved moments are not affected.", "استعادة كل الإعدادات إلى قيمها الافتراضية؟ لن تتأثر اللحظات المحفوظة."),
    "set.reset_done": ("Settings restored", "استُعيدت الإعدادات"),
    "set.seconds": ("{n} s", "{n} ث"),

    # ---------------------------------------------------------------- about
    "ab.title": ("Help & about", "المساعدة وحول التطبيق"),
    "ab.version": ("Version {version} · by Jotech", "الإصدار {version} · من Jotech"),
    "ab.how": ("How it works", "طريقة العمل"),
    "ab.how1": ("EchoRewind listens to the sound your PC plays — calls, lectures, videos — and keeps the last few minutes in memory.",
                "يستمع EchoRewind إلى الصوت الذي يشغّله جهازك — المكالمات والمحاضرات والفيديوهات — ويحتفظ بآخر بضع دقائق في الذاكرة."),
    "ab.how2": ("Missed something? Press {hotkey}. Replay any part, slower if you like, or read it as text.",
                "فاتك شيء؟ اضغط {hotkey}. أعد تشغيل أيّ جزء، بسرعة أبطأ إن شئت، أو اقرأه نصًا."),
    "ab.how3": ("Save the moments that matter. Everything else is overwritten automatically.",
                "احفظ اللحظات المهمة. أمّا الباقي فيُستبدَل تلقائيًا."),
    "ab.shortcuts": ("Shortcuts", "الاختصارات"),
    "ab.panel_keys": ("In the Rewind panel: Space play/pause · ←/→ move 5 s · Ctrl+C copy · Esc close",
                      "في لوحة الترجيع: المسافة للتشغيل/الإيقاف · ←/→ للتنقل 5 ث · Ctrl+C للنسخ · Esc للإغلاق"),
    "ab.privacy": ("Privacy", "الخصوصية"),
    "ab.privacy_body": ("EchoRewind Pro makes no network connections and has no account. Captured sound lives only in memory. Saved moments stay in your user folder until you delete them.",
                        "لا يتصل EchoRewind Pro بالإنترنت ولا يحتاج إلى حساب. يبقى الصوت المُلتقط في الذاكرة فقط، وتبقى اللحظات المحفوظة في مجلد المستخدم حتى تحذفها."),
    "ab.privacy_policy": ("Read the privacy policy", "قراءة سياسة الخصوصية"),
    "ab.support": ("Support", "الدعم"),
    "ab.support_body": ("Questions or problems? Write to us — include the diagnostic info so we can help faster.",
                        "أسئلة أو مشكلات؟ راسلنا وأرفق معلومات التشخيص لنساعدك أسرع."),
    "ab.copy_email": ("Copy email address", "نسخ البريد الإلكتروني"),
    "ab.copy_diag": ("Copy diagnostic info", "نسخ معلومات التشخيص"),
    "ab.open_logs": ("Open log folder", "فتح مجلد السجلات"),
    "ab.diag_copied": ("Diagnostic info copied (no audio or transcripts included)", "نُسخت معلومات التشخيص (دون أيّ صوت أو نصوص)"),
    "ab.licenses": ("Third-party notices", "إشعارات الأطراف الثالثة"),
    "ab.tour": ("Show the welcome tour", "عرض الجولة الترحيبية"),

    # ---------------------------------------------------------------- onboarding
    "ob.next": ("Next", "التالي"),
    "ob.back": ("Back", "السابق"),
    "ob.skip": ("Skip", "تخطٍّ"),
    "ob.done": ("Start listening", "ابدأ الاستماع"),
    "ob.p1_title": ("Never miss what was said", "لن يفوتك ما قيل بعد اليوم"),
    "ob.p1_body": ("EchoRewind Pro quietly keeps the last few minutes of your PC's sound in memory — a call, a lecture, a video — so you can replay it or read it whenever something slips by.",
                   "يحتفظ EchoRewind Pro بهدوء بآخر بضع دقائق من صوت جهازك في الذاكرة — مكالمة أو محاضرة أو فيديو — لتعيد سماعها أو تقرأها كلما فاتك شيء."),
    "ob.p2_title": ("Private by design", "الخصوصية أولًا"),
    "ob.p2_a": ("Sound stays in memory and is overwritten continuously.", "يبقى الصوت في الذاكرة ويُستبدَل باستمرار."),
    "ob.p2_b": ("Nothing is saved to disk unless you choose Save or Export.", "لا يُحفظ شيء على القرص إلا إذا اخترت الحفظ أو التصدير."),
    "ob.p2_c": ("Transcription runs on this PC — no account, no internet.", "يعمل التفريغ النصي على هذا الجهاز — بلا حساب ولا إنترنت."),
    "ob.p2_d": ("Memory is cleared when your PC locks (you can change this).", "تُمسح الذاكرة عند قفل الجهاز (يمكنك تغيير ذلك)."),
    "ob.p3_title": ("Your rewind button", "زر الترجيع الخاص بك"),
    "ob.p3_body": ("Press this shortcut from any app to open Rewind. Click the box to choose different keys.",
                   "اضغط هذا الاختصار من أيّ تطبيق لفتح الترجيع. انقر المربع لاختيار مفاتيح أخرى."),
    "ob.p3_try": ("Try it now: play a video, wait a few seconds, then press the shortcut.", "جرّبه الآن: شغّل فيديو، وانتظر بضع ثوانٍ، ثم اضغط الاختصار."),

    # ---------------------------------------------------------------- errors & dialogs
    "err.title": ("EchoRewind Pro", "EchoRewind Pro"),
    "err.unexpected": ("Something went wrong, but EchoRewind is still running. Details were written to the log.",
                       "حدث خطأ ما، لكن EchoRewind لا يزال يعمل. سُجّلت التفاصيل في ملف السجل."),
    "err.copy_details": ("Copy details", "نسخ التفاصيل"),
    "err.tr.no_model": ("The speech model for this setting isn't installed. Choose another model in Settings or reinstall the app.",
                        "نموذج الكلام لهذا الخيار غير مثبت. اختر نموذجًا آخر في الإعدادات أو أعد تثبيت التطبيق."),
    "err.tr.no_audio": ("Select at least half a second of audio.", "حدّد نصف ثانية من الصوت على الأقل."),
    "err.tr.cancelled": ("Transcription cancelled.", "أُلغي التفريغ."),
    "err.tr.engine": ("The speech engine reported a problem. Please try again.", "أبلغ محرك الكلام عن مشكلة. حاول مرة أخرى."),
    "err.tr.engine_crashed": ("The speech engine stopped unexpectedly. Press Transcribe to try again.", "توقف محرك الكلام بشكل غير متوقع. اضغط «تفريغ نصي» للمحاولة مجددًا."),
    "err.tr.model_damaged": ("The speech model files are damaged. Repair or reinstall EchoRewind Pro (Settings › Apps › EchoRewind Pro › Advanced options › Repair).",
                             "ملفات نموذج الكلام تالفة. أصلح EchoRewind Pro أو أعد تثبيته (الإعدادات › التطبيقات › EchoRewind Pro › خيارات متقدمة › إصلاح)."),
    "err.ex.permission": ("Windows didn't allow saving there. Choose another folder.", "لم يسمح Windows بالحفظ هناك. اختر مجلدًا آخر."),
    "err.ex.disk_full": ("The disk is full. Free some space and try again.", "القرص ممتلئ. أفرغ بعض المساحة ثم حاول مجددًا."),
    "err.ex.folder_missing": ("That folder no longer exists.", "لم يعد ذلك المجلد موجودًا."),
    "err.ex.empty": ("There is no audio in the selection.", "لا يوجد صوت في التحديد."),
    "err.ex.too_long": ("That selection is too long to export.", "التحديد أطول من أن يُصدَّر."),
    "err.ex.other": ("The file couldn't be saved: {detail}", "تعذّر حفظ الملف: {detail}"),
    "err.play": ("The sound couldn't be played: {detail}", "تعذّر تشغيل الصوت: {detail}"),
    "err.db_restored": ("Your saved moments were damaged and have been restored from the latest backup.", "تضررت اللحظات المحفوظة واستُعيدت من أحدث نسخة احتياطية."),
    "err.db_reset": ("Your saved moments file was damaged and no backup was available, so a new one was started. The damaged file was kept in the data folder.",
                     "تضرر ملف اللحظات المحفوظة ولم تتوفر نسخة احتياطية، فبُدئ ملف جديد. احتُفظ بالملف التالف في مجلد البيانات."),
    "err.settings_reset": ("Your settings file was damaged and has been reset.", "تضرر ملف الإعدادات وأُعيد ضبطه."),
    "dlg.yes": ("Yes", "نعم"),
    "dlg.cancel": ("Cancel", "إلغاء"),
    "dlg.delete": ("Delete", "حذف"),
    "dlg.ok": ("OK", "حسنًا"),
    "dlg.close": ("Close", "إغلاق"),

    # ---------------------------------------------------------------- languages & misc
    "lang.auto": ("Detect automatically", "اكتشاف تلقائي"),
    "lang.ar": ("Arabic", "العربية"),
    "lang.en": ("English", "الإنجليزية"),
    "lang.fr": ("French", "الفرنسية"),
    "lang.es": ("Spanish", "الإسبانية"),
    "lang.de": ("German", "الألمانية"),
    "lang.tr": ("Turkish", "التركية"),
    "lang.ur": ("Urdu", "الأردية"),
    "lang.fa": ("Persian", "الفارسية"),
    "lang.hi": ("Hindi", "الهندية"),
    "lang.id": ("Indonesian", "الإندونيسية"),
    "lang.it": ("Italian", "الإيطالية"),
    "lang.pt": ("Portuguese", "البرتغالية"),
    "lang.ru": ("Russian", "الروسية"),
    "lang.zh": ("Chinese", "الصينية"),
    "lang.ja": ("Japanese", "اليابانية"),
    "lang.ko": ("Korean", "الكورية"),
    "unit.s": ("{n} s", "{n} ث"),
    "unit.min": ("{n} min", "{n} د"),
    "unit.mb": ("{n} MB", "{n} ميغابايت"),
}


def set_language(code: str) -> str:
    """'en', 'ar' or 'system'. Returns the language actually used."""
    global _LANG
    if code == "system":
        code = system_language()
    _LANG = "ar" if code == "ar" else "en"
    return _LANG


def system_language() -> str:
    candidates = []
    try:
        if os.name == "nt":
            import ctypes
            buf = ctypes.create_unicode_buffer(85)
            if ctypes.windll.kernel32.GetUserDefaultLocaleName(buf, 85):
                candidates.append(buf.value)
    except Exception:
        pass
    for var in ("LC_ALL", "LC_MESSAGES", "LANG"):
        if os.environ.get(var):
            candidates.append(os.environ[var])
    try:
        candidates.append(locale.getlocale()[0] or "")
    except Exception:
        pass
    for c in candidates:
        if c and c.lower().startswith("ar"):
            return "ar"
    return "en"


def language() -> str:
    return _LANG


def is_rtl() -> bool:
    return _LANG == "ar"


def t(key: str, **values) -> str:
    pair = S.get(key)
    if pair is None:
        text = key
    else:
        text = pair[1] if _LANG == "ar" and pair[1] else pair[0]
    if values:
        try:
            text = text.format(**values)
        except (KeyError, IndexError, ValueError):
            pass
    return text


def seconds_label(n: float) -> str:
    n = int(round(n))
    if n >= 60 and n % 60 == 0:
        return t("unit.min", n=n // 60)
    return t("unit.s", n=n)


def fmt_datetime(dt) -> str:
    """Language-neutral date and time, e.g. 2026-11-30 · 14:05."""
    return dt.strftime("%Y-%m-%d · %H:%M")


def minutes_phrase(n: int) -> str:
    """'3 minutes' / '3 دقائق' with correct Arabic number agreement."""
    if _LANG == "ar":
        if n == 1:
            return "دقيقة واحدة"
        if n == 2:
            return "دقيقتين"
        if 3 <= n <= 10:
            return f"{n} دقائق"
        return f"{n} دقيقة"
    return "1 minute" if n == 1 else f"{n} minutes"


def language_name(code: str) -> str:
    return t(f"lang.{code}") if f"lang.{code}" in S else code
