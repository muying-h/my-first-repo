import logging
from rest_framework.decorators import api_view
from rest_framework.response import Response
from django.shortcuts import get_object_or_404
from profiles.models import StudentProfile
from universities.models import University, Admission
from .engine import RuleRecommendEngine

logger = logging.getLogger('recommend')

@api_view(['POST'])
def recommend(request):
    profile_id = request.data.get('profile_id')
    if not profile_id:
        return Response({'code': 'PROFILE_REQUIRED', 'message': '缺少 profile_id'}, status=400)
    profile = get_object_or_404(StudentProfile, pk=profile_id)

    candidates = []
    for uni in University.objects.all():
        for major in uni.majors.all():
            # 取该专业最新一年的招生数据，新增年份后无需改代码
            admission = Admission.objects.filter(major=major).order_by('-year').first()
            if admission:
                candidates.append((uni, major, admission))

    try:
        engine = RuleRecommendEngine()
        results = engine.recommend(profile, candidates)
        logger.info(f"profile_id={profile_id}, candidates={len(results)}")
        return Response({
            'ai_enabled': False,
            'degraded': False,
            'notice': '以下为规则初筛结果：按院校层次、地域与成绩排名打分，仅供参考。'
                      '如需逐校判断把握，请点击“评估报考把握”获取 AI 结论。',
            'candidates': results,
        })
    except Exception as e:
        logger.error(f"recommend error: {e}")
        return Response({'code': 'RECOMMEND_ERROR', 'message': str(e)}, status=500)