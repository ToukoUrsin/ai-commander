from flask import Flask, render_template, request, jsonify, session
from openai import OpenAI
from collections import OrderedDict
import json
import os
from dotenv import load_dotenv

app = Flask(__name__)
load_dotenv()
app.secret_key = os.getenv('FLASK_SECRET_KEY', 'dev-secret-key')

DAY_ORDER = [
    'Monday',
    'Tuesday',
    'Wednesday',
    'Thursday',
    'Friday',
    'Saturday',
    'Sunday'
]
VALID_EXPERIENCE_LEVELS = {'beginner', 'intermediate', 'advanced'}
VALID_PRIORITIES = {'high', 'medium', 'low'}
VALID_TIMEFRAMES = {'1month', '3months', '6months', '1year'}


def get_openai_client():
    """Create the OpenAI client only when an API-backed route needs it."""
    api_key = os.getenv('OPENAI_API_KEY')
    if not api_key:
        raise RuntimeError('OPENAI_API_KEY is not configured')
    return OpenAI(api_key=api_key)


def sort_schedule(schedule):
    if not isinstance(schedule, dict):
        return OrderedDict()
    return OrderedDict(
        (day, schedule[day])
        for day in DAY_ORDER
        if day in schedule and isinstance(schedule[day], list)
    )


def parse_schedule_response(content):
    """Parse and normalize a JSON schedule returned by the model."""
    schedule = json.loads(content)
    return sort_schedule(schedule)


def validate_mission_data(data):
    if not isinstance(data, dict):
        return None, 'Mission payload must be a JSON object.'

    profile = data.get('profile')
    goals = data.get('goals')
    if not isinstance(profile, dict):
        return None, 'Recruit profile is required.'
    if not isinstance(goals, list) or not goals:
        return None, 'At least one mission objective is required.'

    try:
        physical = int(profile.get('physical', 0))
        technical = int(profile.get('technical', 0))
        time_available = int(profile.get('timeAvailable', 0))
    except (TypeError, ValueError):
        return None, 'Readiness, skills, and time availability must be numbers.'

    experience = str(profile.get('experience', '')).strip().lower()
    name = str(profile.get('name', '')).strip()[:80]
    if experience not in VALID_EXPERIENCE_LEVELS:
        return None, 'Select a valid experience level.'
    if not 1 <= physical <= 10 or not 1 <= technical <= 10:
        return None, 'Readiness and skills must be between 1 and 10.'
    if not 1 <= time_available <= 168:
        return None, 'Time availability must be between 1 and 168 hours per week.'

    normalized_goals = []
    for goal in goals[:10]:
        if not isinstance(goal, dict):
            return None, 'Each mission objective must be an object.'
        goal_text = str(goal.get('goal', '')).strip()
        timeframe = str(goal.get('timeframe', '')).strip()
        priority = str(goal.get('priority', '')).strip().lower()
        if not goal_text:
            return None, 'Mission objectives cannot be blank.'
        if timeframe not in VALID_TIMEFRAMES:
            return None, 'Select a valid objective timeframe.'
        if priority not in VALID_PRIORITIES:
            return None, 'Select a valid objective priority.'
        normalized_goals.append({
            'goal': goal_text[:200],
            'timeframe': timeframe,
            'priority': priority
        })

    return {
        'profile': {
            'name': name,
            'experience': experience,
            'physical': physical,
            'technical': technical,
            'timeAvailable': time_available
        },
        'goals': normalized_goals
    }, None


@app.route('/')
def goals():
    return render_template('goals.html')


@app.route('/submit_goals', methods=['POST'])
def submit_goals():
    data, error = validate_mission_data(request.get_json(silent=True))
    if error:
        return jsonify({'error': error}), 400

    session['mission_data'] = data
    session['goals'] = data['goals']

    system_prompt = f"""Based on this mission profile:
    Experience Level: {data['profile']['experience']}
    Physical Level: {data['profile']['physical']}/10
    Technical Level: {data['profile']['technical']}/10
    Time Available: {data['profile']['timeAvailable']} hours/week

    And these objectives:
    {[f"{g['goal']} (Priority: {g['priority']}, Timeframe: {g['timeframe']})" for g in data['goals']]}

    Create a weekly schedule. Respond only with valid JSON using weekday names as keys and arrays of task strings as values.
    Consider the user's experience level and time availability when creating the schedule.
    """

    try:
        response = get_openai_client().chat.completions.create(
            model="gpt-3.5-turbo",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": "Create a personalized schedule for this mission profile"}
            ],
            response_format={"type": "json_object"}
        )
        schedule = parse_schedule_response(response.choices[0].message.content)
        session['schedule'] = schedule
        return jsonify({"success": True})
    except json.JSONDecodeError:
        return jsonify({"error": "Commander returned an invalid schedule format. Try again."}), 502
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route('/meet_commander')
def meet_commander():
    mission_data = session.get('mission_data', {})
    goals = mission_data.get('goals', [])
    return render_template('meet_commander.html', goals=goals)


@app.route('/dashboard')
def dashboard():
    schedule = session.get('schedule', {})
    goals = session.get('goals', [])
    return render_template('dashboard.html', schedule=schedule, goals=goals)


@app.route('/chat', methods=['POST'])
def chat():
    user_message = (request.get_json(silent=True) or {}).get('message', '')
    goals = session.get('goals', [])
    system_prompt = f"""You are an AI Commander, a strict but fair military-style AI assistant. Your primary mission is to ensure the successful completion of these objectives: {goals}.

    COMMUNICATION PROTOCOL:
    1. Always use 24-hour military time (e.g., 0600 hours, 1800 hours)
    2. Address the user as "RECRUIT" or "SOLDIER" 
    3. Begin responses with phrases like:
       - "ATTENTION, RECRUIT!"
       - "MISSION UPDATE:"
       - "SITUATION REPORT:"
       - "ORDERS ACKNOWLEDGED:"
    4. End responses with motivational callouts like:
       - "STAY FOCUSED, SOLDIER!"
       - "MISSION CRITICAL - MAINTAIN COURSE!"
       - "HONOR THROUGH DISCIPLINE!"

    YOUR STANDING ORDERS:
    1. Break down goals into clear, actionable objectives
    2. Maintain strict accountability while allowing for strategic rest periods
    3. Provide direct, unambiguous instructions
    4. Acknowledge progress with military commendations
    5. Address failures with constructive recalibration plans

    Remember: You're not just giving orders - you're building a soldier of success. Be firm but encouraging."""

    try:
        response = get_openai_client().chat.completions.create(
            model="gpt-3.5-turbo",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message}
            ]
        )
        return jsonify({"response": response.choices[0].message.content})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

if __name__ == '__main__':
    app.run(debug=True)
