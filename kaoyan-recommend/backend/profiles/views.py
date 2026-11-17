from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework import status
from django.shortcuts import get_object_or_404
from .models import StudentProfile
from .serializers import StudentProfileSerializer

@api_view(['POST'])
def create_profile(request):
    serializer = StudentProfileSerializer(data=request.data)
    if serializer.is_valid():
        serializer.save()
        return Response(serializer.data, status=status.HTTP_201_CREATED)
    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@api_view(['GET'])
def get_profile(request, profile_id):
    """实验8：报考顾问页按 profile_id 读取背景，用于预填表单。"""
    profile = get_object_or_404(StudentProfile, pk=profile_id)
    return Response(StudentProfileSerializer(profile).data)