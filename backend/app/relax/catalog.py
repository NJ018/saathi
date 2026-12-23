"""What the Relax Together page needs to show its library and setup screens, built from the checked
content and from the same settings models that validate sessions, so the page and the server can never
disagree about a limit."""
from functools import lru_cache

from app.relax import activities, content

# Themes for stories written on request: fixed choices, so nothing a user types reaches the model.
STORY_THEMES = ("forest", "sea", "moon", "rain", "garden", "mountain", "train", "animal-friend")
STORY_LENGTHS = {"short": (250, 450), "medium": (400, 650)}     # words


def limits(model: type[activities.Settings]) -> dict[str, dict]:
    """Each setting's default, bounds and choices, from the model's JSON schema."""
    schema = model.model_json_schema()
    found = {}
    for name, field in schema["properties"].items():
        options = field.get("anyOf", [field])
        entry = {"default": field.get("default")}
        for option in options:
            for key in ("minimum", "maximum", "enum", "type"):
                if key in option and option.get("type") != "null":
                    entry[key] = option[key]
            if option.get("type") == "null":
                entry["optional"] = True
        if "const" in field:
            entry["enum"] = [field["const"]]
        found[name] = entry
    return found


@lru_cache
def build() -> dict:
    stories = content.stories().values()
    return {
        "environments": list(activities.ENVIRONMENTS),
        "sounds": list(activities.SOUNDS),
        "languages": list(activities.LANGUAGES),
        "activities": [
            {"id": key, "timer": "always" if key in activities.TIMED else "optional"
             if key in activities.OPTIONAL_TIMER else "none", "settings": limits(model)}
            for key, model in activities.SETTINGS.items()
        ],
        "stories": [
            {"id": story.id, "category": story.category, "ages": story.ages, "languages": list(story.languages),
             "title": story.title, "minutes": {language: story.minutes(language) for language in story.languages},
             "words": {language: story.words(language) for language in story.languages}}
            for story in stories
        ],
        "story_themes": list(STORY_THEMES),
        "story_lengths": list(STORY_LENGTHS),
        "scripts": [
            {"id": script.id, "theme": script.theme, "title": script.title, "summary": script.summary,
             "minutes": list(content.SCRIPT_MINUTES), "base_seconds": script.base_seconds,
             "steps": [{"at": step.at, "text": step.text} for step in script.steps]}
            for script in content.scripts().values()
        ],
        "prompts": [{"id": prompt.id, "theme": prompt.theme, "text": prompt.text}
                    for prompt in content.prompts().values()],
        "cues": content.cues(),
    }
