import type { Platform } from './targetingSetType'


export type PostStatus = 'candidate' | 'approved' | 'rejected' | 'liked' | 'failed'


export interface Post {
  id: number
  runId: number
  platform: Platform
  postCode: string
  url: string
  content: string | null
  postedAt: string | null
  likeCount: number | null
  searchKeyword: string
  status: PostStatus
  likedAt: string | null
  createdAt: string
  authorId: number
  authorHandle: string
  authorDisplayName: string | null
  isAuthorBlocked: boolean
}


export interface PostListResponse {
  postList: Post[]
}


// 플랫폼별 안전 상한(back의 config/platform.py)과 최근 사용량·잠금 상태
export interface LikeUsage {
  platform: Platform
  dailyLikeLimit: number
  hourlyLikeLimit: number
  dailyLikedCount: number            // 최근 24시간 좋아요 시도 수(실패한 클릭 포함)
  hourlyLikedCount: number
  minIntervalSec: number
  maxIntervalSec: number
  dailyVisitLimit: number | null     // null이면 방문 상한 없음
  dailyVisitedCount: number
  minVisitIntervalSec: number
  maxVisitIntervalSec: number
  activeStartHour: number | null     // null이면 활동 시간대 제한 없음
  activeEndHour: number | null
  riskLockHour: number
  riskUnlockAt: string | null        // 활동 제한·본인 인증 감지 후 잠금 중이면 풀리는 시각
}


export interface LikeUsageListResponse {
  likeUsageList: LikeUsage[]
}
