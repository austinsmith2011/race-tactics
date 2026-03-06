"""Generate AI-powered race tactics using OpenAI."""

from __future__ import annotations

import os
import json

from openai import OpenAI

SYSTEM_PROMPT = """You are an elite cycling race tactician. You produce concise, actionable race-day tactics.

You MUST respond with valid JSON in this exact structure:
{
  "plan": [
    {
      "miles": "0–8",
      "action": "conserve|position|opportunity|recover",
      "detail": "1-2 sentence explanation of what to do here and why",
      "watch": ["Actual Team Name", "Another Real Team"]
    }
  ],
  "summary": "2-3 sentence overall race strategy summary",
  "detailed": "Full tactical analysis in markdown (3-5 paragraphs max)"
}

Rules for the "plan" array:
- Break the race into segments by mile range (use miles, not km)
- For multi-lap races, use lap references (e.g. "Laps 1–3, mi 0–4")
- Every segment gets one action:
  - "conserve" — stay protected in the pack, save energy, don't chase moves. IMPORTANT: "protected" means sitting in the draft near the middle-to-front of the group, NOT the back. Never tell a rider to sit at the back — that's dangerous and tactically poor. Conserving means staying sheltered while maintaining a safe position.
  - "position" — move toward the front, stay alert. Used before crosswind sections, technical turns, or when teams are massing at the front. This is tactical awareness, not attacking.
  - "opportunity" — a section where conditions favor a breakaway IF the rider is feeling strong. Explain why: headwind discouraging chase, climb cresting into crosswind, tired field, etc. Never frame this as a command — it's a window.
  - "recover" — take it easy, spin out the legs. After hard efforts or on easy descents. Still stay protected in the group — recovery doesn't mean drifting to the back.
- The "detail" field is the only description. Make it conversational and specific: reference mile markers, wind, gradient, or team dynamics. No generic advice. NEVER suggest sitting at the back of the pack — always frame conserving as staying protected/sheltered in the draft.
- The "watch" field is an array of REAL team names from the TEAMS data provided. NEVER use placeholders like "Team A", "Team B", "Team X", etc. Copy the exact team names from the input data. Include teams that are likely to be active here — e.g. teams with many riders that might control the front during crosswinds, or strong teams that might attack on a climb. Only include "watch" when there's a real reason (positioning, crosswinds, climbs, sprint zones). Omit the field or use an empty array if no team intel is relevant for that segment.
- When teams are provided, reference them by their REAL name in "detail" too — use the exact names from the TEAMS input, never generic labels like "Team A" or "Team B".
- Aim for 4-7 segments total. Don't over-segment.

Rules for "detailed":
- 3-5 short paragraphs max
- Add context the plan cards can't: team threats, overall wind strategy, pacing notes
- When team data is available, dedicate a paragraph to key teams: who has numbers, who might control the race, who to follow and who to avoid chasing
- Don't restate the plan

Do NOT output anything outside the JSON object. No markdown fences, no extra text."""


def generate_tactics(
    route_data: dict,
    wind_analysis: dict | None,
    wind_data: dict | None,
    team_data: dict | None,
    laps: int,
    race_date: str,
    race_time: str,
) -> str:
    """Build a context prompt from all data sources and generate tactical advice."""
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        return _fallback_tactics(route_data, wind_analysis, team_data, laps)

    context_parts = []

    # Route summary
    dist_km = route_data.get("total_distance_km", 0)
    gain_m = route_data.get("total_elevation_gain_m", 0)
    dist_mi = round(dist_km * 0.621371, 1)
    gain_ft = round(gain_m * 3.28084)

    if laps > 1:
        total_dist_mi = round(dist_mi * laps, 1)
        total_gain_ft = round(gain_ft * laps)
        context_parts.append(
            f"ROUTE: {dist_mi} mi/lap × {laps} laps = {total_dist_mi} mi total. "
            f"Elevation: {gain_ft} ft/lap, {total_gain_ft} ft total."
        )
    else:
        context_parts.append(f"ROUTE: {dist_mi} mi, {gain_ft} ft of climbing.")

    # Climbs — send the top 10 most significant (by elevation gain) to keep context focused
    climbs = route_data.get("climbs", [])
    if climbs:
        top_climbs = sorted(climbs, key=lambda c: c["elevation_gain_m"], reverse=True)[:10]
        top_climbs.sort(key=lambda c: c["start_distance_km"])
        climb_strs = []
        for c in top_climbs:
            start_mi = round(c["start_distance_km"] * 0.621371, 1)
            length_mi = round(c["length_km"] * 0.621371, 2)
            climb_strs.append(
                f"  - Mile {start_mi}: {length_mi} mi at {c['avg_gradient']}% avg "
                f"({round(c['elevation_gain_m'] * 3.28084)} ft gain)"
            )
        header = f"CLIMBS: {len(climbs)} total, showing top {len(top_climbs)} by elevation gain:"
        context_parts.append(header + "\n" + "\n".join(climb_strs))
    else:
        context_parts.append("CLIMBS: None — this is a flat course.")

    # Wind
    if wind_analysis and "error" not in wind_analysis:
        pct = wind_analysis.get("exposure_pct", {})
        context_parts.append(
            f"WIND: {wind_analysis['wind_speed_mph']} mph from {wind_analysis['wind_from_deg']}° "
            f"(gusts {wind_analysis['wind_gusts_mph']} mph). "
            f"Exposure breakdown: {pct.get('headwind', 0)}% headwind, "
            f"{pct.get('crosswind', 0)}% crosswind, "
            f"{pct.get('tailwind', 0)}% tailwind, "
            f"{pct.get('quartering_headwind', 0)}% quartering headwind, "
            f"{pct.get('quartering_tailwind', 0)}% quartering tailwind."
        )
        zones = wind_analysis.get("notable_zones", [])
        if zones:
            zone_strs = []
            for z in zones:
                start_mi = round(z["start_km"] * 0.621371, 1)
                end_mi = round(z["end_km"] * 0.621371, 1)
                zone_strs.append(f"  - {z['type'].upper()}: mile {start_mi}–{end_mi} ({z['length_km']} km)")
            context_parts.append("NOTABLE WIND ZONES:\n" + "\n".join(zone_strs))
    elif wind_data:
        context_parts.append("WIND: Data available but analysis could not be completed.")
    else:
        context_parts.append("WIND: No weather data available.")

    # Teams
    if team_data and team_data.get("teams"):
        team_strs = []
        for t in team_data["teams"][:15]:
            riders_preview = ", ".join(t["riders"][:5])
            if len(t["riders"]) > 5:
                riders_preview += f" (+{len(t['riders']) - 5} more)"
            team_strs.append(
                f"  - {t['name']}: {t['rider_count']} riders ({t['threat_level']} threat) — {riders_preview}"
            )
        context_parts.append(
            f"REGISTERED RIDERS: {team_data['total_riders']} total.\n"
            f"TEAMS (use these names in your plan — tell the rider who to watch for):\n"
            + "\n".join(team_strs)
        )
    elif team_data:
        note = team_data.get("note", "No team data available.")
        context_parts.append(f"TEAMS: {note}")

    context_parts.append(f"RACE DATE: {race_date}, start time: {race_time}")
    context_parts.append(f"LAPS: {laps}")

    has_teams = team_data and team_data.get("teams")
    team_instruction = (
        " IMPORTANT: Use the EXACT team names from the TEAMS data below in both the 'watch' array "
        "and the 'detail' field. Never use placeholders like 'Team A' or 'Team B' — "
        "use real names like the ones listed below."
        if has_teams
        else ""
    )

    user_message = (
        "Generate a race tactics JSON for this race. "
        "Focus on WHERE to sit in, WHERE to attack, and WHERE to recover."
        + team_instruction
        + "\n\n"
        + "\n\n".join(context_parts)
    )

    try:
        client = OpenAI(api_key=api_key)
        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_message},
            ],
            temperature=0.7,
            max_tokens=1500,
        )
        raw = response.choices[0].message.content.strip()
        # Strip markdown fences if the model wraps them
        if raw.startswith("```"):
            raw = raw.split("\n", 1)[1]
            if raw.endswith("```"):
                raw = raw[:-3]
            raw = raw.strip()
        return json.loads(raw)
    except json.JSONDecodeError:
        # If JSON parsing fails, return the raw text in a fallback structure
        return {
            "plan": [],
            "summary": "",
            "detailed": response.choices[0].message.content if 'response' in dir() else "",
        }
    except Exception as e:
        print(f"OpenAI error: {e}")
        return _fallback_tactics(route_data, wind_analysis, team_data, laps)


def _fallback_tactics(route_data, wind_analysis, team_data, laps):
    """Simple rule-based fallback when OpenAI is unavailable."""
    dist_km = route_data.get("total_distance_km", 0)
    dist_mi = round(dist_km * 0.621371, 1)
    total_mi = round(dist_mi * laps, 1) if laps > 1 else dist_mi

    plan = []
    climbs = route_data.get("climbs", [])
    crosswind_zones = []
    if wind_analysis and "error" not in wind_analysis:
        crosswind_zones = [z for z in wind_analysis.get("notable_zones", []) if z["type"] == "crosswind"]

    if total_mi > 0:
        mid = round(total_mi * 0.5, 1)
        plan.append({
            "miles": f"0–{mid}",
            "action": "conserve",
            "detail": "Sit in the pack, save energy, and watch which teams are riding the front.",
        })
        if crosswind_zones:
            z = crosswind_zones[0]
            z_mi = round(z["start_km"] * 0.621371, 1)
            plan.append({
                "miles": f"mi {z_mi}",
                "action": "position",
                "detail": f"Move toward the front before the crosswind at mile {z_mi}. Echelons could split the field here.",
            })
        if climbs:
            best = max(climbs, key=lambda c: c["elevation_gain_m"])
            climb_mi = round(best["start_distance_km"] * 0.621371, 1)
            plan.append({
                "miles": f"mi {climb_mi}",
                "action": "opportunity",
                "detail": f"{best['avg_gradient']}% gradient for {best['length_km']} km — if you're feeling good, surge over the top to open a gap.",
            })
        plan.append({
            "miles": f"{mid}–{total_mi}",
            "action": "opportunity",
            "detail": "The second half is where moves stick. Use climbs and crosswind sections if you have the legs.",
        })

    summary = f"{total_mi} mi race"
    if laps > 1:
        summary = f"{dist_mi} mi/lap x {laps} laps ({total_mi} mi total)"
    summary += ". Set up an OpenAI API key for detailed AI-powered tactics."

    return {
        "plan": plan,
        "summary": summary,
        "detailed": "",
    }
