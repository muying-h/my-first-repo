import { createRouter, createWebHistory } from 'vue-router'
import HomeView from '../views/HomeView.vue'
import ProfileForm from '../views/ProfileForm.vue'
import ResultView from '../views/ResultView.vue'
import UniversityList from '../views/UniversityList.vue'
import AdvisorView from '../views/AdvisorView.vue'
import AdvisorTaskView from '../views/AdvisorTaskView.vue'
import HistoryView from '../views/HistoryView.vue'
import ForumView from '../views/ForumView.vue'
import AdminView from '../views/AdminView.vue'
import PlanningView from '../views/PlanningView.vue'
import FeedbackView from '../views/FeedbackView.vue'

const routes = [
  { path: '/', component: HomeView },
  { path: '/profile', component: ProfileForm },
  { path: '/result/:profileId', component: ResultView },
  { path: '/universities', component: UniversityList },
  { path: '/advisor', component: AdvisorView },
  { path: '/advisor/task/:taskNo', component: AdvisorTaskView },
  { path: '/history', component: HistoryView },
  { path: '/forum', component: ForumView },
  { path: '/review', component: AdminView },
  { path: '/planning', component: PlanningView },
  { path: '/feedback', component: FeedbackView },
]

export default createRouter({
  history: createWebHistory(),
  routes,
  scrollBehavior() {
    return { top: 0 }
  },
})
