import { PLATFORM_LABEL } from '../../config/label'
import type { LikeUsage } from '../../type/postType'
import { formatDateTime } from '../../util/format'
import s from './SafetyPanel.module.css'



interface SafetyPanelProps {
  likeUsageList: LikeUsage[] | null
}


// 오랜만에 쓸 때 놓치기 쉬운 것들. 상한 값은 back의 config/platform.py에서만 바꾼다
const CAUTION_LIST = [
  "실행 전에 '브라우저(로그인)' 화면에서 tmx 계정으로 로그인돼 있는지 확인하세요. 로그인된 계정으로 좋아요가 눌려요.",
  "'활동 제한 감지'나 '본인 인증 요구'로 끝났다면 잠금이 풀려도 바로 다시 돌리지 마세요. 앱에서 계정 경고를 먼저 확인하고, 상한을 낮춘 뒤 재개하세요.",
  '상한과 대기 간격은 계정 보호용이에요. 올릴 때는 경고 없이 1~2주가 지난 뒤 조금씩 올리세요.',
  "실행 중에는 브라우저 화면을 보기만 하세요. 직접 클릭·스크롤하면 진행이 꼬일 수 있어요.",
  "PC가 절전에 들어가거나 Docker가 꺼지면 실행이 '중단됨'으로 끝나요.",
  '처음 쓰는 원본 게시글·세트는 승인 모드로 결과를 먼저 확인하세요.',
]


function formatHourRange(likeUsage: LikeUsage): string {
  if (likeUsage.activeStartHour === null || likeUsage.activeEndHour === null) return '제한 없음'
  return `${likeUsage.activeStartHour}~${likeUsage.activeEndHour}시`
}


function SafetyPanel({ likeUsageList }: SafetyPanelProps) {
  return (
    <section className={s.panel}>
      <h2>안전 상한과 주의사항</h2>
      <p className="muted">
        상한은 지금부터 거꾸로 센 24시간·1시간 기준이며, 실행을 나눠도 합산돼요. 실패한 클릭도 좋아요 수에 포함돼요.
      </p>
      <table>
        <thead>
          <tr>
            <th>플랫폼</th>
            <th>좋아요 (24시간 · 1시간)</th>
            <th>좋아요 간격</th>
            <th>프로필 방문 (24시간)</th>
            <th>활동 시간대</th>
            <th>제한 감지 잠금</th>
          </tr>
        </thead>
        <tbody>
          {likeUsageList?.map((likeUsage) => (
            <tr key={likeUsage.platform}>
              <td>{PLATFORM_LABEL[likeUsage.platform]}</td>
              <td>
                {likeUsage.dailyLikedCount}/{likeUsage.dailyLikeLimit} · {likeUsage.hourlyLikedCount}/{likeUsage.hourlyLikeLimit}
              </td>
              <td>
                {likeUsage.minIntervalSec}~{likeUsage.maxIntervalSec}초
              </td>
              <td>
                {likeUsage.dailyVisitLimit === null
                  ? '제한 없음'
                  : `${likeUsage.dailyVisitedCount}/${likeUsage.dailyVisitLimit} (간격 ${likeUsage.minVisitIntervalSec}~${likeUsage.maxVisitIntervalSec}초)`}
              </td>
              <td>{formatHourRange(likeUsage)}</td>
              <td>
                {likeUsage.riskUnlockAt ? (
                  <strong className={s.locked}>🔒 {formatDateTime(likeUsage.riskUnlockAt)}까지 잠김</strong>
                ) : (
                  `없음 (감지 시 ${likeUsage.riskLockHour}시간)`
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <ul className={s.cautionList}>
        {CAUTION_LIST.map((caution) => (
          <li key={caution}>{caution}</li>
        ))}
      </ul>
      <dl className={s.glossary}>
        <dt>하루 좋아요 상한</dt>
        <dd>차면 실행이 '좋아요 상한 도달'로 끝나고, 풀리는 시각 전에는 실행 버튼이 막혀요.</dd>
        <dt>시간당 상한</dt>
        <dd>차면 실행이 멈추지 않고 자리가 날 때까지 기다렸다가 이어서 진행해요.</dd>
        <dt>활동 시간대</dt>
        <dd>이 시간대에만 실행할 수 있고, 돌던 실행도 시간대를 벗어나면 끝나요.</dd>
        <dt>제한 감지 잠금</dt>
        <dd>활동 제한·본인 인증 화면이 뜨면 즉시 멈추고, 정해진 시간 동안 그 플랫폼 실행과 승인을 막아요.</dd>
      </dl>
    </section>
  )
}


export default SafetyPanel
