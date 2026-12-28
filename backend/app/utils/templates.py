"""Explicitly labeled offline pre-production template builder.

Used ONLY when no LLM API key (GEMINI_API_KEY / OPENAI_API_KEY) is configured,
so creators can review, edit, and prepare shot lists before adding live API keys.
Never generates fake video clips and is always tagged generation_mode='template_draft'.
"""

from __future__ import annotations

from typing import Any, Dict, List

from app.config import DEFAULT_NEGATIVE_CONTINUITY, FORMAT_SPECS


def build_template_story(project: Dict[str, Any], characters: List[Dict[str, Any]]) -> Dict[str, Any]:
    idea = project["story_idea"].strip()
    lead = characters[0]["name"].split(" (")[0] if characters else "Aarav"
    sidekick = characters[1]["name"].split(" (")[0] if len(characters) > 1 else "Chikoo"
    is_short = project["video_format"] == "shorts"
    return {
        "source": "template_draft",
        "title_hi": f"{lead} और {sidekick} का अनोखा सफर",
        "hook": f"क्या आपने सोचा है? {idea} — लेकिन तभी कुछ ऐसा हुआ जिसने सब बदल दिया!",
        "synopsis": (
            f"यह एक परिवार के अनुकूल 3D एनिमेटेड कहानी का ड्राफ्ट है जो इस विचार पर आधारित है: '{idea}'. "
            f"{lead} और {sidekick} एक मज़ेदार चुनौती का सामना करते हैं, एक-दूसरे पर भरोसा करते हैं, "
            f"और एक दिल छू लेने वाली सीख के साथ लौटते हैं।"
        ),
        "outline": [
            {"act": "Opening Hook", "summary": f"तुरंत ध्यान खींचने वाला क्षण जहाँ {lead} समस्या देखता है।"},
            {"act": "Discovery & Conflict", "summary": f"{sidekick} के साथ मज़ेदार कोशिश और एक अप्रत्याशित मोड़।"},
            {"act": "Climax & Teamwork", "summary": "दोनों मिलकर सूझबूझ से समाधान निकालते हैं।"},
            {"act": "Heartwarming Ending", "summary": "मुस्कान, स्पष्ट सीख और अगले एपिसोड का हल्का संकेत।"},
        ],
        "moral": "सच्ची समझदारी और दोस्ती से बड़ी से बड़ी मुश्किल आसान हो जाती है।",
        "format_note": "Fast vertical hook (<3s)" if is_short else "Cinematic opening with clear 3-act pacing",
    }


def build_template_world_bible(project: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [
        {
            "id": "loc_courtyard",
            "name": "Sunlit Indian Courtyard Workshop",
            "description": (
                "Cozy sunlit terrace courtyard with terracotta floor tiles, potted marigolds, "
                "wooden workbench filled with playful brass gadgets, warm painted plaster walls, "
                "soft blue twilight-to-golden-hour sky."
            ),
            "lighting": "Warm golden rim light from camera left, soft teal skylight fill, floating dust motes",
            "master_prompt": (
                "Cozy sunlit Indian courtyard terrace workshop, terracotta tiles, marigold pots, "
                "wooden workbench with colorful brass gadgets, warm golden hour sunlight, Pixar-inspired 3D set"
            ),
        },
        {
            "id": "loc_lane",
            "name": "Magical Banyan Garden Path",
            "description": (
                "Charming winding stone pathway shaded by an ancient banyan tree hung with glowing "
                "paper lanterns, soft green foliage, warm fireflies."
            ),
            "lighting": "Warm amber lantern pools balanced against gentle dusk teal shadows",
            "master_prompt": (
                "Whimsical Indian garden lane beneath an ancient banyan tree, glowing amber paper lanterns, "
                "soft mossy stones, stylized 3D animated environment, cinematic depth of field"
            ),
        },
    ]


def build_template_scenes(
    project: Dict[str, Any],
    characters: List[Dict[str, Any]],
    world_bible: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    spec = FORMAT_SPECS.get(project["video_format"], FORMAT_SPECS["shorts"])
    target = int(project["target_duration"])
    clip_len = spec["recommended_clip_seconds"]
    count = max(3, min(12 if project["video_format"] == "shorts" else 16, round(target / clip_len)))
    per_scene = round(max(4.0, min(12.0, target / count)), 1)

    lead = characters[0] if characters else None
    second = characters[1] if len(characters) > 1 else lead
    lead_name = lead["name"].split(" (")[0] if lead else "Narrator"
    second_name = second["name"].split(" (")[0] if second else lead_name
    idea = project["story_idea"].strip()
    ratio = spec["aspect_ratio"]
    style = project["visual_style"]

    beats = [
        ("Opening Hook", "medium close-up", "dynamic push-in", "warm golden rim light", lead_name,
         f"अरे देखो! आज कुछ बहुत ही कमाल का होने वाला है!", "soft whoosh and sparkling chime", "playful"),
        ("Setting the Scene", "wide establishing shot", "gentle crane down", "bright afternoon sunlight", "Narrator",
         f"यह कहानी शुरू होती है एक दिलचस्प विचार से: {idea[:80]}।", "distant birds, light breeze, wooden clicks", "warm_wonder"),
        ("Curious Discovery", "over-the-shoulder", "subtle slow pan right", "warm amber backlight", second_name,
         "वाह! क्या यह सच में काम करेगा? चलो अभी जाँचते हैं!", "gentle metallic tick and happy beep", "adventure"),
        ("First Attempt", "medium shot", "tracking sideways", "crisp golden sunlight", lead_name,
         "बस थोड़ा सा और ध्यान… ओह नहीं, ये तो उल्टा हो गया!", "playful spring boing and soft rustle", "playful"),
        ("Funny Reaction", "close-up", "quick subtle tilt", "soft teal bounce light", second_name,
         "हा हा! मैंने कहा था न, जल्दबाज़ी में जादू नहीं होता!", "gentle comic whistle and warm chuckle", "playful"),
        ("Smart Teamwork", "two-shot medium", "slow arc around characters", "glowing lantern dusk", lead_name,
         "चलो इस बार साथ मिलकर और शांत दिमाग से कोशिश करते हैं।", "soft footsteps and gentle chime rise", "heartwarming"),
        ("Magical Breakthrough", "low angle heroic wide", "sweeping dolly back", "radiant golden burst", "Narrator",
         "और जैसे ही दोनों ने दिल से मिलकर काम किया, चारों ओर खुशियों की रोशनी फैल गई!", "warm shimmering swell", "adventure"),
        ("Joyful Resolution", "warm medium close-up", "gentle pull out", "sunset amber glow", lead_name,
         "याद रखो दोस्तों, साथ और समझदारी से हर सपना सच हो सकता है!", "uplifting flute chime", "heartwarming"),
    ]

    scenes: List[Dict[str, Any]] = []
    for i in range(count):
        beat = beats[i % len(beats)]
        title, framing, camera, lighting, speaker, dialogue_hi, sfx, mood = beat
        loc = world_bible[i % len(world_bible)]
        active_chars = [c for c in [lead, second] if c]
        if i == 0 and lead:
            active_chars = [lead]
        char_desc = " ".join(c["master_prompt"] for c in active_chars)
        char_ids = [c["id"] for c in active_chars]
        neg = DEFAULT_NEGATIVE_CONTINUITY + " " + " ".join(
            c.get("negative_prompt", "") for c in active_chars[:2]
        )

        video_prompt = (
            f"Aspect ratio {ratio}, 24fps. {style}. "
            f"Characters: {char_desc} "
            f"Location: {loc['master_prompt']}. "
            f"Action: {title} — expressive 3D character performance illustrating '{idea[:100]}'. "
            f"Camera: {framing}, {camera}. Lighting: {lighting}. "
            f"Consistent character proportions, outfits, colors, and props across shots."
        )
        scenes.append(
            {
                "scene_number": i + 1,
                "title": f"{title} ({i + 1}/{count})",
                "duration_sec": per_scene,
                "location": loc["name"],
                "framing": framing,
                "camera_movement": camera,
                "action": f"{title}: Characters bring '{idea[:80]}' to life with expressive gestures.",
                "lighting_mood": lighting,
                "speaker": speaker,
                "dialogue_hi": dialogue_hi if speaker != "Narrator" else "",
                "narration_hi": dialogue_hi if speaker == "Narrator" else "",
                "sfx_cue": sfx,
                "music_mood": mood,
                "transition": "cut" if i < count - 1 else "fade_out",
                "character_ids": char_ids,
                "video_prompt": video_prompt,
                "negative_prompt": neg.strip()[:950],
            }
        )
    return scenes


def build_template_youtube_package(project: Dict[str, Any], story: Dict[str, Any]) -> Dict[str, Any]:
    idea = project["story_idea"].strip()[:60]
    is_short = project["video_format"] == "shorts"
    return {
        "source": "template_draft",
        "titles": [
            f"{story.get('title_hi', 'नई 3D कहानी')} | Hindi 3D Animation {'#Shorts' if is_short else ''}".strip(),
            f"{idea} — मज़ेदार 3D कार्टून कहानी हिंदी में",
            f"एक छोटी सी गलती और बड़ा जादू! | Family Hindi Story",
        ],
        "description": (
            f"{story.get('synopsis', '')}\n\n"
            f"सीख: {story.get('moral', '')}\n\n"
            "यह एक मूल (original) परिवार-अनुकूल 3D एनिमेटेड कहानी है।"
        ),
        "keywords": [
            "hindi 3d animation",
            "moral story hindi",
            "family cartoon hindi",
            "animated story",
            "youtube shorts hindi" if is_short else "hindi animated episode",
        ],
        "hashtags": (
            ["#HindiStory", "#3DAnimation", "#Shorts", "#MoralStories"]
            if is_short
            else ["#HindiStory", "#3DAnimation", "#KidsAndFamily", "#AnimatedStory"]
        ),
        "thumbnail_prompt": (
            f"Vibrant Pixar-inspired 3D cartoon YouTube thumbnail, expressive surprised protagonist "
            f"in foreground with warm golden rim lighting, clean colorful Indian courtyard background, "
            f"high contrast, focal subject on right third, room on left for bold short Hindi text, no watermark"
        ),
        "pinned_comment": "आपको इस कहानी का सबसे मज़ेदार हिस्सा कौन सा लगा? नीचे कमेंट में बताइए!",
        "ai_disclosure_note": (
            "Before publishing on YouTube, review YouTube's current 'Altered or synthetic content' "
            "disclosure setting in YouTube Studio and disclose AI-generated visuals/audio as required."
        ),
    }
