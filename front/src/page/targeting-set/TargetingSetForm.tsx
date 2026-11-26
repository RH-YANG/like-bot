import { useState } from 'react'
import { LANGUAGE_LABEL, PLATFORM_LABEL, SUPPORTED_PLATFORM_LIST } from '../../config/label'
import type { Language, Platform, SaveTargetingSetRequest, TargetingSet } from '../../type/targetingSetType'
import { parseKeywordText } from '../../util/format'
import s from './TargetingSetForm.module.css'



interface TargetingSetFormProps {
  targetingSet: TargetingSet | null      // null이면 새로 만들기
  isSubmitting: boolean
  onSubmit: (request: SaveTargetingSetRequest) => void
  onCancel: () => void
}


interface FormValue {
  name: string
  platform: Platform
  sourcePostUrl: string
  goalCount: string
  maxScanCount: string
  maxRunMinute: string
  maxPostAgeHour: string
  maxLikeCount: string
  language: Language
  isVerifiedExcluded: boolean
  authorCooldownDay: string
  searchKeywordText: string
  excludeKeywordText: string
}


const DEFAULT_FORM_VALUE: FormValue = {
  name: '',
  platform: 'threads',
  sourcePostUrl: '',
  goalCount: '50',
  maxScanCount: '500',
  maxRunMinute: '150',
  maxPostAgeHour: '72',
  maxLikeCount: '',
  language: 'ko',
  isVerifiedExcluded: true,
  authorCooldownDay: '14',
  searchKeywordText: '',
  excludeKeywordText: '',
}


function toFormValue(targetingSet: TargetingSet | null): FormValue {
  if (!targetingSet) return DEFAULT_FORM_VALUE
  return {
    name: targetingSet.name,
    platform: targetingSet.platform,
    sourcePostUrl: targetingSet.sourcePostUrl ?? '',
    goalCount: String(targetingSet.goalCount),
    maxScanCount: String(targetingSet.maxScanCount),
    maxRunMinute: String(targetingSet.maxRunMinute),
    maxPostAgeHour: targetingSet.maxPostAgeHour === null ? '' : String(targetingSet.maxPostAgeHour),
    maxLikeCount: targetingSet.maxLikeCount === null ? '' : String(targetingSet.maxLikeCount),
    language: targetingSet.language,
    isVerifiedExcluded: targetingSet.isVerifiedExcluded,
    authorCooldownDay: String(targetingSet.authorCooldownDay),
    searchKeywordText: targetingSet.searchKeywordList.join('\n'),
    excludeKeywordText: targetingSet.excludeKeywordList.join('\n'),
  }
}


// 빈 칸은 '제한 없음'(null)으로 보낸다
function toNullableNumber(text: string): number | null {
  return text.trim() === '' ? null : Number(text)
}


function TargetingSetForm({ targetingSet, isSubmitting, onSubmit, onCancel }: TargetingSetFormProps) {
  // --- state
  const [formValue, setFormValue] = useState<FormValue>(() => toFormValue(targetingSet))

  // instagram은 원본 게시글의 좋아요 누른 사람이 대상이라 검색어·언어·제외 키워드를 쓰지 않는다
  const isInstagram = formValue.platform === 'instagram'

  // --- handler
  const handleChange = <K extends keyof FormValue>(key: K, value: FormValue[K]) => {
    setFormValue((current) => ({ ...current, [key]: value }))
  }

  const handleSubmit = (event: React.FormEvent) => {
    event.preventDefault()
    onSubmit({
      name: formValue.name,
      platform: formValue.platform,
      sourcePostUrl: isInstagram ? formValue.sourcePostUrl.trim() : null,
      goalCount: Number(formValue.goalCount),
      maxScanCount: Number(formValue.maxScanCount),
      maxRunMinute: Number(formValue.maxRunMinute),
      maxPostAgeHour: toNullableNumber(formValue.maxPostAgeHour),
      maxLikeCount: toNullableNumber(formValue.maxLikeCount),
      language: formValue.language,
      isVerifiedExcluded: formValue.isVerifiedExcluded,
      authorCooldownDay: Number(formValue.authorCooldownDay),
      searchKeywordList: isInstagram ? [] : parseKeywordText(formValue.searchKeywordText),
      excludeKeywordList: isInstagram ? [] : parseKeywordText(formValue.excludeKeywordText),
    })
  }

  return (
    <form className={s.form} onSubmit={handleSubmit}>
      <h2>{targetingSet ? `세트 수정: ${targetingSet.name}` : '새 타겟팅 세트'}</h2>

      <label className={s.field}>
        <span>이름</span>
        <input value={formValue.name} onChange={(e) => handleChange('name', e.target.value)} required />
        <small className={s.hint}>실행 화면에서 세트를 고를 때 보이는 이름이에요.</small>
      </label>
      <label className={s.field}>
        <span>플랫폼</span>
        <select value={formValue.platform} onChange={(e) => handleChange('platform', e.target.value as Platform)}>
          {SUPPORTED_PLATFORM_LIST.map((platform) => (
            <option key={platform} value={platform}>
              {PLATFORM_LABEL[platform]}
            </option>
          ))}
        </select>
        <small className={s.hint}>
          {isInstagram
            ? '원본 게시글에 좋아요를 누른 사람들의 최신 글에 좋아요를 눌러요.'
            : '검색어로 최근 게시글을 찾아 조건에 맞는 글에 좋아요를 눌러요.'}{' '}
          좋아요는 '브라우저(로그인)' 화면에 로그인된 계정으로 눌려요.
        </small>
      </label>
      {isInstagram && (
        <label className={s.field}>
          <span>원본 게시글 링크</span>
          <input
            placeholder="https://www.instagram.com/p/..."
            value={formValue.sourcePostUrl}
            onChange={(e) => handleChange('sourcePostUrl', e.target.value)}
            required
          />
          <small className={s.hint}>
            이 글에 좋아요를 누른 사람을 앞에서부터 모아요(웹에서는 약 100명까지 보일 수 있어요). tmx와 관심사가 맞는 사람들이 반응한
            글을 고르세요. /p/ 와 /reel/ 링크 모두 돼요.
          </small>
        </label>
      )}
      {!isInstagram && (
        <label className={s.field}>
          <span>대상 언어</span>
          <select value={formValue.language} onChange={(e) => handleChange('language', e.target.value as Language)}>
            {(Object.keys(LANGUAGE_LABEL) as Language[]).map((language) => (
              <option key={language} value={language}>
                {LANGUAGE_LABEL[language]}
              </option>
            ))}
          </select>
          <small className={s.hint}>본문 글자 중 이 언어의 비율로 판단해요. 다른 언어로 쓴 글은 건너뛰어요.</small>
        </label>
      )}
      <label className={s.field}>
        <span>목표 좋아요 수</span>
        <input type="number" min={1} value={formValue.goalCount} onChange={(e) => handleChange('goalCount', e.target.value)} />
        <small className={s.hint}>
          실행 1회에 누를 개수예요. 채우면 끝나요. 승인 모드에서는 모을 후보 수예요. 플랫폼 하루 상한을 넘겨 누르지는 않아요.
        </small>
      </label>
      <label className={s.field}>
        <span>{isInstagram ? '최대 방문 프로필 수' : '최대 검토 게시글 수'}</span>
        <input type="number" min={1} value={formValue.maxScanCount} onChange={(e) => handleChange('maxScanCount', e.target.value)} />
        <small className={s.hint}>
          {isInstagram
            ? '이만큼 프로필을 열어 보고도 목표를 못 채우면 끝나요. 하루 프로필 방문 상한(상단 표시)과 함께 계산돼요. 비공개·오래된 글 계정이 섞이니 목표의 3~5배가 적당해요.'
            : '이만큼 게시글을 살펴보고도 목표를 못 채우면 끝나요. 조건이 까다로울수록 크게 잡으세요.'}
        </small>
      </label>
      <label className={s.field}>
        <span>최대 실행 시간(분)</span>
        <input type="number" min={1} value={formValue.maxRunMinute} onChange={(e) => handleChange('maxRunMinute', e.target.value)} />
        <small className={s.hint}>
          넘으면 끝나요. 계정 보호용 대기 때문에 생각보다 오래 걸려요(대기 간격은 실행 화면의 '안전 상한' 참고).
        </small>
      </label>
      <label className={s.field}>
        <span>작성자 쿨다운(일)</span>
        <input type="number" min={0} value={formValue.authorCooldownDay} onChange={(e) => handleChange('authorCooldownDay', e.target.value)} />
        <small className={s.hint}>
          같은 계정에 다시 좋아요를 누르기까지 최소 일수예요. 같은 사람에게 자주 누르면 스팸처럼 보여요. 14일 이상을 권해요.
        </small>
      </label>
      <label className={s.field}>
        <span>게시 후 몇 시간 이내</span>
        <input
          type="number"
          min={1}
          placeholder="비우면 제한 없음"
          value={formValue.maxPostAgeHour}
          onChange={(e) => handleChange('maxPostAgeHour', e.target.value)}
        />
        <small className={s.hint}>
          {isInstagram
            ? '그 사람의 최신 글이 이보다 오래됐으면 건너뛰어요. 최근에 활동하는 계정만 남기는 효과가 있어요.'
            : '이보다 오래된 글은 건너뛰어요. 최근 글일수록 알림을 볼 확률이 높아요.'}
        </small>
      </label>
      <label className={s.field}>
        <span>게시글 좋아요 수 상한</span>
        <input
          type="number"
          min={0}
          placeholder="비우면 제한 없음"
          value={formValue.maxLikeCount}
          onChange={(e) => handleChange('maxLikeCount', e.target.value)}
        />
        <small className={s.hint}>
          좋아요가 이보다 많은 글은 건너뛰어요. 반응이 적은 글일수록 알림이 눈에 띄어요. 값을 넣으면 좋아요 수를 숨긴 글도 건너뛰어요.
        </small>
      </label>
      <label className={s.check}>
        <input
          type="checkbox"
          checked={formValue.isVerifiedExcluded}
          onChange={(e) => handleChange('isVerifiedExcluded', e.target.checked)}
        />
        <span>
          인증 배지 계정 제외
          <small className={s.hint}> 유명인·브랜드 계정은 알림이 너무 많아 효과가 적어요.</small>
        </span>
      </label>
      {!isInstagram && (
        <label className={s.field}>
          <span>검색어 (줄바꿈 또는 쉼표로 구분)</span>
          <textarea rows={5} value={formValue.searchKeywordText} onChange={(e) => handleChange('searchKeywordText', e.target.value)} />
          <small className={s.hint}>각 검색어로 최근 게시글을 찾아요. 실행할 때마다 순서를 섞어요.</small>
        </label>
      )}
      {!isInstagram && (
        <label className={s.field}>
          <span>제외 키워드</span>
          <textarea rows={5} value={formValue.excludeKeywordText} onChange={(e) => handleChange('excludeKeywordText', e.target.value)} />
          <small className={s.hint}>본문에 하나라도 들어 있으면 건너뛰어요(대소문자 무시). 광고·홍보 글을 거를 때 써요.</small>
        </label>
      )}

      <div className={s.buttonRow}>
        <button type="submit" className="primary" disabled={isSubmitting}>
          저장
        </button>
        <button type="button" onClick={onCancel}>
          취소
        </button>
      </div>
    </form>
  )
}


export default TargetingSetForm
