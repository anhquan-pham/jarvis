"""Offer the model only the tools a message is likely to need, so a small model chooses better.

This changes what is shown, never what is permitted: tools.allowed_tools still decides that.
When in doubt, every allowed tool is shown.
"""
import re

MORE = "more_tools"
MORE_SCHEMA = {"type": "function", "function": {
    "name": MORE,
    "description": "Show all your other tools. Call this if none of the offered tools can do what the user asked.",
    "parameters": {"type": "object", "properties": {}, "required": []},
}}

# Always shown: the everyday actions, and notes, which can come up in any message.
CORE = {"open_app", "open_url", "web_search", "open_path", "remember", "suggest_note"}
# Already limited to the messages that need them by tools.allowed_tools.
GATED = {"see_screen", "gmail_search", "gmail_read", "gmail_send", "gmail_trash",
         "browser_open", "browser_read", "browser_click", "browser_type"}

APP = ("app_read", "app_click", "app_type", "app_keys")
PAGE = ("list_tabs", "read_page", "page_click", "page_type", "close_tab")
FILES = ("list_files", "read_file", "edit_file", "write_file", "run_command", "find_files")

# (words in the message, tools they bring)
GROUPS = [(re.compile(rf"\b(?:{words})\b", re.I), names) for words, names in (
    (r"click|press|type|scroll|select|choose|load|play|pause|send|message|chat|go to|search (?:in|on)|"
     r"button|window|app|inside|library|steps?", APP + PAGE),
    (r"tabs?|chrome|website|web ?page|page|site|link|youtube|github|chatgpt|claude", PAGE),
    (r"close|quit|exit", ("close_app", "close_tab", "close_browser", "app_read", "app_click")),
    (r"browser", ("close_browser", *PAGE)),
    (r"volume|louder|quieter|mute|unmute|sound", ("volume",)),
    (r"files?|folders?|directory|documents?|downloads|desktop|drive|code|script|project|readme|pdf|"
     r"run|command|powershell|terminal|install|git|fix|edit|create|write|rename|move|copy|delete|find|where is|"
     r"[\w-]+\.\w{1,5}|[a-z]:\\", FILES),
    (r"remember|forget|memory|note[sd]?|did i|i (?:said|told)|we (?:talked|discussed)|last time|past chats?|history",
     ("forget", "list_memory", "search_chats")),
    (r"deadlines?|assignments?|labs?|quiz(?:zes)?|exams?|due|homework|course|school|d2l|class(?:es)?|"
     r"finished|submitted|handed in|test reminder", ("get_deadlines", "mark_assignment", "test_reminder")),
    (r"courses?|class(?:es)?|lectures?|slides|notes?|chapters?|weeks?|modules?|units?|syllabus|outline|"
     r"labs?|assignments?|rubric|exams?|quiz(?:zes)?|study|school|sait|[a-z]{4} ?\d{3}|pdf",
     ("search_courses", "read_course_file")),
    (r"remind(?:ers?| me)?|alarm", ("add_reminder", "list_reminders", "cancel_reminder")),
    (r"web interface|dashboard|your (?:web|page)", ("open_jarvis",)),
    (r"e-?mails?|gmail|inbox|mails?", ()),  # the mail tools are gated, this only counts as a match
    (r"screen|screenshot", APP),
    (r"open|launch|start|search|look up|google|who|what is|news|weather|price", ()),
)]


def pick(message: str, earlier: list[str], allowed: set[str]) -> set[str]:
    """The tools to show. `earlier` holds the last few user messages, so follow-ups keep their tools."""
    matched, names = False, set()
    for text in (message, *earlier):
        for pattern, group in GROUPS:
            if pattern.search(text):
                matched = True
                names.update(group)
    # Nothing recognised in this message or the ones before it: do not guess.
    if not matched:
        return set(allowed)
    return (names | CORE | GATED) & allowed
