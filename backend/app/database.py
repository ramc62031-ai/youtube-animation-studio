"""SQLite persistence layer for projects, characters, scenes, jobs, and agent events."""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

from app.config import DB_PATH, DEFAULT_NEGATIVE_CONTINUITY, DEFAULT_VISUAL_STYLE

_LOCK = threading.Lock()


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def _json_loads(value: Optional[str], fallback: Any) -> Any:
    if not value:
        return fallback
    try:
        return json.loads(value)
    except (ValueError, TypeError):
        return fallback


STARTER_CHARACTERS: List[Dict[str, Any]] = [
    {
        "id": "char_aarav",
        "name": "Aarav (आरव)",
        "role": "Curious Young Inventor",
        "age_category": "child (9 yrs)",
        "appearance": (
            "Original 9-year-old Indian boy with warm medium-brown skin, big expressive "
            "dark brown eyes, rounded cheeks, tousled short black hair, bright friendly smile"
        ),
        "outfit": "Mustard-yellow knit hoodie with rolled sleeves, dark slate cargo shorts, teal canvas sneakers, small leather tool satchel",
        "color_palette": "mustard marigold, studio teal, warm cream, slate charcoal",
        "personality": "Optimistic, inventive, quick-thinking, kind-hearted, occasionally rushes before double-checking",
        "voice_style": "Bright, curious, energetic young Hindi speaker with expressive warmth",
        "tts_voice": "hi-IN-MadhurNeural",
        "accent_color": "#E8A035",
        "master_prompt": (
            "Aarav, an original stylized 3D animated 9-year-old Indian boy inventor with warm medium-brown skin, "
            "large expressive dark brown eyes, tousled black hair, wearing a mustard-yellow knit hoodie with rolled sleeves, "
            "dark slate cargo shorts, teal canvas sneakers, and a small brown leather tool satchel across his chest."
        ),
        "negative_prompt": DEFAULT_NEGATIVE_CONTINUITY + ", do not age Aarav up, do not remove mustard hoodie or satchel",
        "is_starter": 1,
    },
    {
        "id": "char_chikoo",
        "name": "Chikoo (चीकू)",
        "role": "Loyal Mini Helper Robot",
        "age_category": "companion robot",
        "appearance": (
            "Compact knee-high rounded vintage-futuristic helper robot with brushed cream ceramic body, "
            "warm brass joint trim, curved dark glass visor displaying glowing teal circular eyes, "
            "single tiny copper antenna with a softly glowing amber tip"
        ),
        "outfit": "Built-in miniature brass utility belt pouch and tiny spinning propeller cap tucked on back",
        "color_palette": "warm cream, brushed brass, glowing teal, amber light",
        "personality": "Cheerful, funny, slightly dramatic, loyal, communicates with witty Hindi quips and gentle beeps",
        "voice_style": "Playful, slightly upbeat crisp Hindi voice with friendly comedic timing",
        "tts_voice": "hi-IN-SwaraNeural",
        "accent_color": "#2FA4A9",
        "master_prompt": (
            "Chikoo, an original cute knee-high stylized 3D animated helper robot with a rounded cream ceramic shell, "
            "brushed brass joints, curved dark visor showing two expressive glowing teal circular eyes, "
            "and a tiny copper antenna topped with a warm amber bulb."
        ),
        "negative_prompt": DEFAULT_NEGATIVE_CONTINUITY + ", keep Chikoo small and rounded, never make it menacing or realistic metal",
        "is_starter": 1,
    },
    {
        "id": "char_dadi",
        "name": "Dadi (दादी)",
        "role": "Wise Storyteller Grandmother",
        "age_category": "older adult (68 yrs)",
        "appearance": (
            "Gentle joyful 68-year-old Indian grandmother with warm laugh lines, twinkling dark eyes "
            "behind thin round gold spectacles, silver-streaked hair tied in a neat low bun with a tiny white jasmine flower"
        ),
        "outfit": "Soft sage-green cotton kurta, warm marigold-bordered woven shawl draped over shoulders, comfortable tan sandals",
        "color_palette": "sage green, marigold gold, warm ivory, antique brass",
        "personality": "Calm, witty, affectionate, full of clever stories and gentle wisdom",
        "voice_style": "Warm, soothing, affectionate elder Hindi storytelling voice",
        "tts_voice": "hi-IN-SwaraNeural",
        "accent_color": "#7BAE7F",
        "master_prompt": (
            "Dadi, an original stylized 3D animated 68-year-old Indian grandmother with warm laugh lines, "
            "thin round gold spectacles, silver-streaked hair in a neat bun with a tiny jasmine clip, "
            "wearing a soft sage-green cotton kurta and a woven shawl with a marigold-gold border."
        ),
        "negative_prompt": DEFAULT_NEGATIVE_CONTINUITY + ", keep gold spectacles and sage kurta with marigold shawl consistent",
        "is_starter": 1,
    },
]


class StudioDatabase:
    """Thread-safe SQLite store for the animation studio."""

    def __init__(self, db_path: Path = DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()
        self._seed_starter_characters()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with _LOCK, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS characters (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    role TEXT NOT NULL DEFAULT '',
                    age_category TEXT NOT NULL DEFAULT '',
                    appearance TEXT NOT NULL DEFAULT '',
                    outfit TEXT NOT NULL DEFAULT '',
                    color_palette TEXT NOT NULL DEFAULT '',
                    personality TEXT NOT NULL DEFAULT '',
                    voice_style TEXT NOT NULL DEFAULT '',
                    tts_voice TEXT NOT NULL DEFAULT 'hi-IN-MadhurNeural',
                    accent_color TEXT NOT NULL DEFAULT '#E8A035',
                    reference_image_path TEXT,
                    master_prompt TEXT NOT NULL DEFAULT '',
                    negative_prompt TEXT NOT NULL DEFAULT '',
                    is_starter INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS projects (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    story_idea TEXT NOT NULL,
                    video_format TEXT NOT NULL DEFAULT 'shorts',
                    target_duration INTEGER NOT NULL DEFAULT 30,
                    language TEXT NOT NULL DEFAULT 'hi',
                    tone TEXT NOT NULL DEFAULT 'heartwarming adventure',
                    audience TEXT NOT NULL DEFAULT 'family-friendly',
                    visual_style TEXT NOT NULL,
                    character_ids_json TEXT NOT NULL DEFAULT '[]',
                    status TEXT NOT NULL DEFAULT 'draft',
                    generation_mode TEXT NOT NULL DEFAULT 'unstarted',
                    story_json TEXT NOT NULL DEFAULT '{}',
                    world_bible_json TEXT NOT NULL DEFAULT '[]',
                    youtube_json TEXT NOT NULL DEFAULT '{}',
                    qc_json TEXT NOT NULL DEFAULT '{}',
                    music_path TEXT,
                    music_source TEXT,
                    final_video_path TEXT,
                    final_video_verified INTEGER NOT NULL DEFAULT 0,
                    final_video_meta_json TEXT NOT NULL DEFAULT '{}',
                    subtitle_path TEXT,
                    error_message TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS scenes (
                    id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    scene_number INTEGER NOT NULL,
                    title TEXT NOT NULL,
                    duration_sec REAL NOT NULL DEFAULT 6.0,
                    location TEXT NOT NULL DEFAULT '',
                    framing TEXT NOT NULL DEFAULT 'medium shot',
                    camera_movement TEXT NOT NULL DEFAULT 'gentle dolly in',
                    action TEXT NOT NULL DEFAULT '',
                    lighting_mood TEXT NOT NULL DEFAULT 'warm golden hour',
                    speaker TEXT NOT NULL DEFAULT 'Narrator',
                    dialogue_hi TEXT NOT NULL DEFAULT '',
                    narration_hi TEXT NOT NULL DEFAULT '',
                    sfx_cue TEXT NOT NULL DEFAULT '',
                    music_mood TEXT NOT NULL DEFAULT 'warm_wonder',
                    transition TEXT NOT NULL DEFAULT 'cut',
                    character_ids_json TEXT NOT NULL DEFAULT '[]',
                    video_prompt TEXT NOT NULL DEFAULT '',
                    negative_prompt TEXT NOT NULL DEFAULT '',
                    video_path TEXT,
                    video_provider TEXT,
                    video_status TEXT NOT NULL DEFAULT 'pending',
                    video_error TEXT,
                    voice_path TEXT,
                    voice_provider TEXT,
                    voice_status TEXT NOT NULL DEFAULT 'pending',
                    voice_duration_sec REAL,
                    voice_error TEXT,
                    sfx_path TEXT,
                    sfx_status TEXT NOT NULL DEFAULT 'pending',
                    attempts INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    job_type TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'queued',
                    progress INTEGER NOT NULL DEFAULT 0,
                    current_agent TEXT,
                    current_message TEXT,
                    agent_states_json TEXT NOT NULL DEFAULT '{}',
                    error_message TEXT,
                    started_at TEXT,
                    finished_at TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS job_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_id TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    agent_id TEXT,
                    level TEXT NOT NULL DEFAULT 'info',
                    message TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (job_id) REFERENCES jobs(id) ON DELETE CASCADE
                );
                """
            )

    def _seed_starter_characters(self) -> None:
        now = utc_now()
        with _LOCK, self._connect() as conn:
            count = conn.execute("SELECT COUNT(*) FROM characters").fetchone()[0]
            if count > 0:
                return
            for ch in STARTER_CHARACTERS:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO characters (
                        id, name, role, age_category, appearance, outfit, color_palette,
                        personality, voice_style, tts_voice, accent_color,
                        reference_image_path, master_prompt, negative_prompt, is_starter,
                        created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?, ?, ?)
                    """,
                    (
                        ch["id"],
                        ch["name"],
                        ch["role"],
                        ch["age_category"],
                        ch["appearance"],
                        ch["outfit"],
                        ch["color_palette"],
                        ch["personality"],
                        ch["voice_style"],
                        ch["tts_voice"],
                        ch["accent_color"],
                        ch["master_prompt"],
                        ch["negative_prompt"],
                        ch["is_starter"],
                        now,
                        now,
                    ),
                )

    # ---------------- Characters ----------------
    def _row_to_character(self, row: sqlite3.Row) -> Dict[str, Any]:
        d = dict(row)
        d["is_starter"] = bool(d.get("is_starter"))
        d["has_reference_image"] = bool(
            d.get("reference_image_path") and Path(d["reference_image_path"]).is_file()
        )
        return d

    def list_characters(self) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM characters ORDER BY is_starter DESC, created_at ASC"
            ).fetchall()
            return [self._row_to_character(r) for r in rows]

    def get_character(self, char_id: str) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM characters WHERE id = ?", (char_id,)).fetchone()
            return self._row_to_character(row) if row else None

    def upsert_character(self, data: Dict[str, Any]) -> Dict[str, Any]:
        now = utc_now()
        char_id = data.get("id") or f"char_{uuid.uuid4().hex[:8]}"
        existing = self.get_character(char_id)
        master_prompt = data.get("master_prompt") or (
            f"{data['name']}, original stylized 3D animated character. "
            f"Appearance: {data.get('appearance', '')}. "
            f"Outfit: {data.get('outfit', '')}. "
            f"Color palette: {data.get('color_palette', '')}."
        ).strip()
        negative_prompt = data.get("negative_prompt") or DEFAULT_NEGATIVE_CONTINUITY

        with _LOCK, self._connect() as conn:
            if existing:
                conn.execute(
                    """
                    UPDATE characters SET
                        name=?, role=?, age_category=?, appearance=?, outfit=?,
                        color_palette=?, personality=?, voice_style=?, tts_voice=?,
                        accent_color=?, master_prompt=?, negative_prompt=?, updated_at=?
                    WHERE id=?
                    """,
                    (
                        data.get("name", existing["name"]),
                        data.get("role", existing["role"]),
                        data.get("age_category", existing["age_category"]),
                        data.get("appearance", existing["appearance"]),
                        data.get("outfit", existing["outfit"]),
                        data.get("color_palette", existing["color_palette"]),
                        data.get("personality", existing["personality"]),
                        data.get("voice_style", existing["voice_style"]),
                        data.get("tts_voice", existing["tts_voice"]),
                        data.get("accent_color", existing["accent_color"]),
                        master_prompt,
                        negative_prompt,
                        now,
                        char_id,
                    ),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO characters (
                        id, name, role, age_category, appearance, outfit, color_palette,
                        personality, voice_style, tts_voice, accent_color,
                        reference_image_path, master_prompt, negative_prompt, is_starter,
                        created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        char_id,
                        data["name"],
                        data.get("role", ""),
                        data.get("age_category", ""),
                        data.get("appearance", ""),
                        data.get("outfit", ""),
                        data.get("color_palette", ""),
                        data.get("personality", ""),
                        data.get("voice_style", ""),
                        data.get("tts_voice", "hi-IN-MadhurNeural"),
                        data.get("accent_color", "#E8A035"),
                        data.get("reference_image_path"),
                        master_prompt,
                        negative_prompt,
                        1 if data.get("is_starter") else 0,
                        now,
                        now,
                    ),
                )
        return self.get_character(char_id)  # type: ignore[return-value]

    def set_character_reference_image(self, char_id: str, path: str) -> Optional[Dict[str, Any]]:
        now = utc_now()
        with _LOCK, self._connect() as conn:
            conn.execute(
                "UPDATE characters SET reference_image_path=?, updated_at=? WHERE id=?",
                (path, now, char_id),
            )
        return self.get_character(char_id)

    def delete_character(self, char_id: str) -> bool:
        with _LOCK, self._connect() as conn:
            cur = conn.execute("DELETE FROM characters WHERE id=?", (char_id,))
            return cur.rowcount > 0

    # ---------------- Projects ----------------
    def _row_to_project(self, row: sqlite3.Row, include_scenes: bool = False) -> Dict[str, Any]:
        d = dict(row)
        d["character_ids"] = _json_loads(d.pop("character_ids_json", "[]"), [])
        d["story"] = _json_loads(d.pop("story_json", "{}"), {})
        d["world_bible"] = _json_loads(d.pop("world_bible_json", "[]"), [])
        d["youtube"] = _json_loads(d.pop("youtube_json", "{}"), {})
        d["qc"] = _json_loads(d.pop("qc_json", "{}"), {})
        d["final_video_meta"] = _json_loads(d.pop("final_video_meta_json", "{}"), {})
        d["final_video_verified"] = bool(
            d.get("final_video_verified")
            and d.get("final_video_path")
            and Path(d["final_video_path"]).is_file()
        )
        if include_scenes:
            d["scenes"] = self.list_scenes(d["id"])
        return d

    def create_project(self, data: Dict[str, Any]) -> Dict[str, Any]:
        now = utc_now()
        project_id = f"proj_{uuid.uuid4().hex[:10]}"
        title = (data.get("title") or "").strip()
        if not title:
            idea = data["story_idea"].strip()
            title = (idea[:52] + "…") if len(idea) > 52 else idea
        char_ids = data.get("character_ids") or ["char_aarav", "char_chikoo"]

        with _LOCK, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO projects (
                    id, title, story_idea, video_format, target_duration, language,
                    tone, audience, visual_style, character_ids_json, status,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'draft', ?, ?)
                """,
                (
                    project_id,
                    title,
                    data["story_idea"].strip(),
                    data.get("video_format", "shorts"),
                    int(data.get("target_duration", 30)),
                    data.get("language", "hi"),
                    data.get("tone", "heartwarming adventure"),
                    data.get("audience", "family-friendly"),
                    data.get("visual_style") or DEFAULT_VISUAL_STYLE,
                    _json_dumps(char_ids),
                    now,
                    now,
                ),
            )
        return self.get_project(project_id, include_scenes=True)  # type: ignore[return-value]

    def list_projects(self) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM projects ORDER BY updated_at DESC").fetchall()
            out = []
            for r in rows:
                p = self._row_to_project(r, include_scenes=False)
                stats = conn.execute(
                    """
                    SELECT COUNT(*) AS total,
                           SUM(CASE WHEN video_status='completed' THEN 1 ELSE 0 END) AS clips_done,
                           SUM(CASE WHEN voice_status='completed' THEN 1 ELSE 0 END) AS voice_done
                    FROM scenes WHERE project_id=?
                    """,
                    (p["id"],),
                ).fetchone()
                p["scene_count"] = stats["total"] or 0
                p["clips_completed"] = stats["clips_done"] or 0
                p["voice_completed"] = stats["voice_done"] or 0
                out.append(p)
            return out

    def get_project(self, project_id: str, include_scenes: bool = True) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone()
            return self._row_to_project(row, include_scenes=include_scenes) if row else None

    def update_project(self, project_id: str, fields: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        json_map = {
            "character_ids": "character_ids_json",
            "story": "story_json",
            "world_bible": "world_bible_json",
            "youtube": "youtube_json",
            "qc": "qc_json",
            "final_video_meta": "final_video_meta_json",
        }
        allowed_plain = {
            "title",
            "story_idea",
            "video_format",
            "target_duration",
            "language",
            "tone",
            "audience",
            "visual_style",
            "status",
            "generation_mode",
            "music_path",
            "music_source",
            "final_video_path",
            "final_video_verified",
            "subtitle_path",
            "error_message",
        }
        sets: List[str] = []
        vals: List[Any] = []
        for k, v in fields.items():
            if k in json_map:
                sets.append(f"{json_map[k]}=?")
                vals.append(_json_dumps(v))
            elif k in allowed_plain:
                sets.append(f"{k}=?")
                if k == "final_video_verified":
                    vals.append(1 if v else 0)
                else:
                    vals.append(v)
        if not sets:
            return self.get_project(project_id)
        sets.append("updated_at=?")
        vals.append(utc_now())
        vals.append(project_id)

        with _LOCK, self._connect() as conn:
            conn.execute(f"UPDATE projects SET {', '.join(sets)} WHERE id=?", tuple(vals))
        return self.get_project(project_id, include_scenes=True)

    def delete_project(self, project_id: str) -> bool:
        with _LOCK, self._connect() as conn:
            cur = conn.execute("DELETE FROM projects WHERE id=?", (project_id,))
            return cur.rowcount > 0

    # ---------------- Scenes ----------------
    def _row_to_scene(self, row: sqlite3.Row) -> Dict[str, Any]:
        d = dict(row)
        d["character_ids"] = _json_loads(d.pop("character_ids_json", "[]"), [])
        d["has_video_clip"] = bool(d.get("video_path") and Path(d["video_path"]).is_file())
        d["has_voice_audio"] = bool(d.get("voice_path") and Path(d["voice_path"]).is_file())
        d["has_sfx_audio"] = bool(d.get("sfx_path") and Path(d["sfx_path"]).is_file())
        return d

    def list_scenes(self, project_id: str) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM scenes WHERE project_id=? ORDER BY scene_number ASC",
                (project_id,),
            ).fetchall()
            return [self._row_to_scene(r) for r in rows]

    def get_scene(self, scene_id: str) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM scenes WHERE id=?", (scene_id,)).fetchone()
            return self._row_to_scene(row) if row else None

    def replace_scenes(self, project_id: str, scenes: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        now = utc_now()
        with _LOCK, self._connect() as conn:
            conn.execute("DELETE FROM scenes WHERE project_id=?", (project_id,))
            for idx, sc in enumerate(scenes, start=1):
                scene_id = sc.get("id") or f"sc_{uuid.uuid4().hex[:8]}"
                conn.execute(
                    """
                    INSERT INTO scenes (
                        id, project_id, scene_number, title, duration_sec, location,
                        framing, camera_movement, action, lighting_mood, speaker,
                        dialogue_hi, narration_hi, sfx_cue, music_mood, transition,
                        character_ids_json, video_prompt, negative_prompt,
                        video_status, voice_status, sfx_status, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', 'pending', 'pending', ?, ?)
                    """,
                    (
                        scene_id,
                        project_id,
                        int(sc.get("scene_number", idx)),
                        sc.get("title", f"Scene {idx}"),
                        float(sc.get("duration_sec", 6.0)),
                        sc.get("location", ""),
                        sc.get("framing", "medium shot"),
                        sc.get("camera_movement", "gentle dolly in"),
                        sc.get("action", ""),
                        sc.get("lighting_mood", "warm golden hour"),
                        sc.get("speaker", "Narrator"),
                        sc.get("dialogue_hi", ""),
                        sc.get("narration_hi", ""),
                        sc.get("sfx_cue", ""),
                        sc.get("music_mood", "warm_wonder"),
                        sc.get("transition", "cut"),
                        _json_dumps(sc.get("character_ids", [])),
                        sc.get("video_prompt", ""),
                        sc.get("negative_prompt", DEFAULT_NEGATIVE_CONTINUITY),
                        now,
                        now,
                    ),
                )
        return self.list_scenes(project_id)

    def update_scene(self, scene_id: str, fields: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        allowed_plain = {
            "title",
            "duration_sec",
            "location",
            "framing",
            "camera_movement",
            "action",
            "lighting_mood",
            "speaker",
            "dialogue_hi",
            "narration_hi",
            "sfx_cue",
            "music_mood",
            "transition",
            "video_prompt",
            "negative_prompt",
            "video_path",
            "video_provider",
            "video_status",
            "video_error",
            "voice_path",
            "voice_provider",
            "voice_status",
            "voice_duration_sec",
            "voice_error",
            "sfx_path",
            "sfx_status",
            "attempts",
        }
        sets: List[str] = []
        vals: List[Any] = []
        for k, v in fields.items():
            if k == "character_ids":
                sets.append("character_ids_json=?")
                vals.append(_json_dumps(v))
            elif k in allowed_plain:
                sets.append(f"{k}=?")
                vals.append(v)
        if not sets:
            return self.get_scene(scene_id)
        sets.append("updated_at=?")
        vals.append(utc_now())
        vals.append(scene_id)

        with _LOCK, self._connect() as conn:
            conn.execute(f"UPDATE scenes SET {', '.join(sets)} WHERE id=?", tuple(vals))
        return self.get_scene(scene_id)

    # ---------------- Jobs & Events ----------------
    def _row_to_job(self, row: sqlite3.Row) -> Dict[str, Any]:
        d = dict(row)
        d["agent_states"] = _json_loads(d.pop("agent_states_json", "{}"), {})
        return d

    def create_job(self, project_id: str, job_type: str, initial_agents: Dict[str, Any]) -> Dict[str, Any]:
        now = utc_now()
        job_id = f"job_{uuid.uuid4().hex[:10]}"
        with _LOCK, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO jobs (
                    id, project_id, job_type, status, progress, agent_states_json,
                    started_at, created_at, updated_at
                ) VALUES (?, ?, ?, 'running', 0, ?, ?, ?, ?)
                """,
                (job_id, project_id, job_type, _json_dumps(initial_agents), now, now, now),
            )
        return self.get_job(job_id)  # type: ignore[return-value]

    def get_job(self, job_id: str) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
            if not row:
                return None
            job = self._row_to_job(row)
            events = conn.execute(
                "SELECT * FROM job_events WHERE job_id=? ORDER BY id DESC LIMIT 80",
                (job_id,),
            ).fetchall()
            job["events"] = [dict(e) for e in reversed(events)]
            return job

    def get_latest_job_for_project(self, project_id: str) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id FROM jobs WHERE project_id=? ORDER BY created_at DESC LIMIT 1",
                (project_id,),
            ).fetchone()
            return self.get_job(row["id"]) if row else None

    def list_jobs(self, project_id: str, limit: int = 10) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM jobs WHERE project_id=? ORDER BY created_at DESC LIMIT ?",
                (project_id, limit),
            ).fetchall()
            return [self._row_to_job(r) for r in rows]

    def update_job(self, job_id: str, fields: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        sets: List[str] = []
        vals: List[Any] = []
        for k, v in fields.items():
            if k == "agent_states":
                sets.append("agent_states_json=?")
                vals.append(_json_dumps(v))
            elif k in {
                "status",
                "progress",
                "current_agent",
                "current_message",
                "error_message",
                "finished_at",
            }:
                sets.append(f"{k}=?")
                vals.append(v)
        if not sets:
            return self.get_job(job_id)
        sets.append("updated_at=?")
        vals.append(utc_now())
        vals.append(job_id)
        with _LOCK, self._connect() as conn:
            conn.execute(f"UPDATE jobs SET {', '.join(sets)} WHERE id=?", tuple(vals))
        return self.get_job(job_id)

    def log_job_event(
        self,
        job_id: str,
        project_id: str,
        message: str,
        agent_id: Optional[str] = None,
        level: str = "info",
    ) -> None:
        with _LOCK, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO job_events (job_id, project_id, agent_id, level, message, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (job_id, project_id, agent_id, level, message, utc_now()),
            )


db = StudioDatabase()
