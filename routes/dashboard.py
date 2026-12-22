from flask import Blueprint, render_template

from db import models

dashboard_bp = Blueprint('dashboard', __name__)


@dashboard_bp.route('/')
def index():
    stats = models.get_dashboard_stats()
    subnets = models.get_all_subnets()
    recent_scans = models.get_recent_scans(limit=5)
    return render_template('index.html', stats=stats, subnets=subnets,
                           recent_scans=recent_scans)
