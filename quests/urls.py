from django.urls import path
from .views import (
    get_player_quests, update_player_quest_status, list_all_player_quest_states, 
    get_player_active_quests, join_multiplayer_quest,
    get_player_active_quests_by_mc_id, cancel_player_quest
)
from .api_views import (
    list_quests, create_quest, quest_detail,
    update_quest_start_npc, update_quest_objective_npc,
)

from . import studio_views

urlpatterns = [
    path('studio/', studio_views.index),
    path('studio/<slug:code>/', studio_views.project),
    path('studio/<slug:code>/field/', studio_views.field),
    path('list/', list_quests, name='list_quests'),
    path('create/', create_quest, name='create_quest'),
    path('all_player_states/', list_all_player_quest_states, name='list_all_player_quest_states'),
    
    # Player-specific
    path('player/<str:player_id>/', get_player_quests, name='get_player_quests'),
    path('player/<str:player_id>/active/', get_player_active_quests, name='get_player_active_quests'),
    path('player/<str:player_id>/update/', update_player_quest_status, name='update_player_quest_status'),
    path('player/<str:player_id>/cancel/', cancel_player_quest, name='cancel_player_quest'),
    
    # Minecraft specific
    path('minecraft/<str:mc_id>/active/', get_player_active_quests_by_mc_id, name='get_player_active_quests_by_mc_id'),
    
    # Quest specific
    path('<str:quest_id>/join/', join_multiplayer_quest, name='join_multiplayer_quest'),
    path('<str:quest_id>/npc/start/', update_quest_start_npc, name='update_quest_start_npc'),
    path('<str:quest_id>/npc/objective/', update_quest_objective_npc, name='update_quest_objective_npc'),
    path('<str:quest_id>/', quest_detail, name='quest_detail'),
]
