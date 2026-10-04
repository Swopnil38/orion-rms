from django.urls import path

from . import views as v

P = "locations/<uuid:location_id>/assistant/conversations"

urlpatterns = [
    path(P, v.ConversationListView.as_view()),
    path(P + "/<uuid:conversation_id>", v.ConversationDetailView.as_view()),
    path(P + "/<uuid:conversation_id>/messages", v.AskView.as_view()),
    path(P + "/<uuid:conversation_id>/messages/stream", v.AskStreamView.as_view()),
]
