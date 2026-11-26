export type Platform = 'threads' | 'instagram' | 'x'
export type Language = 'ko' | 'ja' | 'en'


export interface SaveTargetingSetRequest {
  name: string
  platform: Platform
  goalCount: number
  maxScanCount: number
  maxRunMinute: number
  maxPostAgeHour: number | null
  maxLikeCount: number | null
  language: Language
  isVerifiedExcluded: boolean
  authorCooldownDay: number
  sourcePostUrl: string | null      // instagram: 좋아요 누른 사람을 대상으로 삼을 원본 게시글
  searchKeywordList: string[]        // threads 전용
  excludeKeywordList: string[]
}


export interface TargetingSet extends SaveTargetingSetRequest {
  id: number
  createdAt: string
  updatedAt: string
}


export interface TargetingSetListResponse {
  targetingSetList: TargetingSet[]
}


export interface SaveTargetingSetResponse {
  targetingSetId: number
}
