"""
--------------------------------------------------------------------------------
MODULE: profile.py (Mobile Sync Extension)
PROJECT: Genesis HR® | Intelligence Systems
VERSION: 2.6.0 (Mobile Integration)
DATE: 2024-05-21
DESCRIPTION: API endpoint for mobile application synchronization.
             Implements intelligent advice logic based on Matrix sectors.
--------------------------------------------------------------------------------
"""

import math
import secrets
from datetime import date, datetime

from flask import Blueprint, abort, jsonify, make_response, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, logout_user

from data import ARCHETYPE_EXTRAS
from models import ArchetypeContent, EvolutionProtocol, SessionArchive
from utils import SYNASTRY_TEXTS, calculate_full_matrix_logic, sum_digits

profile_bp = Blueprint('profile', __name__)


def _calculate_biorhythms_internal(birth_date):
    """Внутренний расчет биоритмов для формирования контекста шаблона"""
    if not birth_date:
        return {"phys": 0, "emot": 0, "intel": 0}
    b_date = birth_date.date() if isinstance(birth_date, datetime) else birth_date
    days = (date.today() - b_date).days
    calc = lambda p: round(math.sin(2 * math.pi * days / p) * 100)
    return {"phys": calc(23), "emot": calc(28), "intel": calc(33)}


@profile_bp.route('/compatibility', methods=['POST'])
@login_required
def profile_compatibility():
    """[ OPERATION: SYNASTRY ] Расчет совместимости арканов"""
    partner_date_str = request.form.get('partner_date')
    try:
        p_date = datetime.strptime(partner_date_str, '%Y-%m-%d').date()

        def to_22(day):
            return day if day <= 22 else day - 22

        a1 = to_22(current_user.birth_date.day)
        a2 = to_22(p_date.day)

        pair_num = a1 + a2
        if pair_num > 22: pair_num -= 22

        description = SYNASTRY_TEXTS.get(pair_num, "Ваш союз — это уникальный кармический узел.")
        return jsonify({"status": "success", "pair_num": pair_num, "description": description})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 400


@profile_bp.route('/api/v1/mobile_sync')
@login_required
def mobile_sync_api():
    """
    Интеллектуальный эндпоинт: объединяет расчеты матрицы, биоритмов и
    генерирует контекстные рекомендации по спорту, питанию и рискам.
    """
    user = current_user

    # Расчет базовых структур Genesis
    d, m, y = user.birth_date.day, user.birth_date.month, user.birth_date.year
    matrix, *_ = calculate_full_matrix_logic(d, m, y)
    bio_data = _calculate_biorhythms_internal(user.birth_date)

    # Инициализация контейнера рекомендаций
    recommendations = {
        "food": "Сбалансированное питание. Поддержание энергетического плато.",
        "sport": "Стандартная активность согласно текущему биоритму.",
        "mind": "Анализ текущих задач и когнитивная настройка.",
        "risk": "Система стабильна. Критических резонансов не обнаружено."
    }

    # --- ЛОГИКА ИНТЕРПРЕТАЦИИ МАТРИЦЫ ---

    # Анализ Сектора 1 (Характер / Воля)
    h_val = str(matrix.get('1', '')).replace('-', '')
    if len(h_val) > 3:
        recommendations["risk"] = "LEADERSHIP_OVERFLOW: Избыточное давление воли. Риск деструктивного доминирования."
        recommendations["mind"] = "Практика 'Тихого Наблюдателя'. Снизьте ментальный контроль над окружением."

    # Анализ Сектора 4 (Здоровье / Физический ресурс)
    if matrix.get('4') == '-':
        recommendations[
            "sport"] = "HEALTH_LOW_RESERVE: Сектор здоровья не активен. Требуется принудительная активация тела (йога, плавание)."
        recommendations["food"] = "Genesis Diet: Исключить стимуляторы и тяжелые жиры. Фокус на гидратации."

    # Интеграция архетипического контента
    arcane_num = sum_digits(d)
    content = ArchetypeContent.query.filter_by(number=arcane_num).first()
    if content:
        recommendations["mind"] = f"Архетип {arcane_num}: {content.description[:150]}..."

    return jsonify({
        "status": "success",
        "node_id": f"GEN_MOBILE_{user.id}",
        "username": user.username,
        "matrix": matrix,
        "bio": bio_data,
        "rec": recommendations,
        "sync_time": datetime.now().isoformat()
    })


@profile_bp.route('/api/v1/evolution_sync')
@login_required
def evolution_sync():
    user = current_user
    d, m, y = user.birth_date.day, user.birth_date.month, user.birth_date.year
    matrix, *_ = calculate_full_matrix_logic(d, m, y)

    # Логіка вибору квестів із бази
    active_quests = []

    # Приклад: Реакція на пустий сектор 4 (Здоров'я)
    if matrix.get('4') == '-':
        quest = EvolutionProtocol.query.filter_by(sector_trigger=4, condition='empty').first()
        if quest:
            active_quests.append({"id": quest.id, "title": quest.title, "xp": quest.xp_reward})

    # Приклад: Реакція на перевантажений сектор 1 (Воля)
    if len(str(matrix.get('1', '')).replace('-', '')) > 3:
        quest = EvolutionProtocol.query.filter_by(sector_trigger=1, condition='overflow').first()
        if quest:
            active_quests.append({"id": quest.id, "title": quest.title, "xp": quest.xp_reward})

    return jsonify({
        "status": "active",
        "rank": "NEOPHYTE",  # Можна розрахувати на основі UserProgress
        "xp_progress": 0.45,
        "matrix": matrix,
        "daily_quests": active_quests,
        "detailed_analysis": ARCHETYPE_EXTRAS.get(sum_digits(d), {})
    })

@profile_bp.get("/cabinet")
@login_required
def cabinet():
    history = (
        SessionArchive.query.filter_by(user_id=current_user.id)
        .order_by(SessionArchive.timestamp.desc(), SessionArchive.id.desc())
        .limit(15)
        .all()
    )
    token = session.get("cabinet_logout_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["cabinet_logout_token"] = token
    response = make_response(render_template(
        "client_cabinet.html", account=current_user, history=history, logout_token=token,
    ))
    response.headers.update({"Cache-Control": "private, no-store", "X-Robots-Tag": "noindex, nofollow"})
    return response


@profile_bp.post("/cabinet/logout")
@login_required
def cabinet_logout():
    expected = session.get("cabinet_logout_token")
    provided = request.form.get("csrf_token", "")
    if not expected or not secrets.compare_digest(expected.encode(), provided.encode()):
        abort(403)
    logout_user()
    session.pop("cabinet_logout_token", None)
    session.pop("user_id", None)
    return redirect(url_for("auth.login"), code=303)
