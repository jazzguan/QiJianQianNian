import { useRef, useState } from 'react'
import { ModelCompareViewer } from '../../components/ModelCompareViewer'
import type { SynchronizedOrbit } from '../../components/ModelCompareViewer'
import type { AgentTaskDetails, AgentVersion, ReferenceAngle, ToolTraceEntry } from '../../types/porcelain'

const VIEW_LABELS = { front: '正面', right: '右侧', back: '背面', left: '左侧', top: '俯视' } as const
const ANGLES = ['front', 'right', 'back', 'left', 'top'] as const
const SURFACE_LABELS = { painted_fine: '彩绘细纹', monochrome_smooth: '单色釉', relief_preserve: '暗刻或浮雕' }
const ATTACHMENT_LABELS: Record<string, string> = {
  none: '无附件', open_ears: '通孔耳', short_ears: '短耳', handles: '把手', other: '其他附件', unknown: '附件待确认',
  hanging_rings: '固定耳与独立垂环', spout: '壶流', lid_knob: '盖钮',
}
const ROLE_LABELS = { shape_texture: '可用于建形与贴图', shape_only: '只辅助建形', reference_only: '仅供观察', exclude: '已排除' }
const ENGINE_LABELS: Record<string, string> = {
  hunyuan: '本地混元 2mini', hunyuan_mv_turbo: '混元 2mv Turbo', hunyuan_cloud: '云端混元', tripo_cloud: 'Tripo', auto: '自动选择',
}
const MOUTH_LABELS = { open: '敞口', sealed: '封口', covered: '有盖', unknown: '器口待确认' }
const STATUS_LABELS = { accepted: '已采纳', rolled_back: '已回滚', rejected: '未通过', observed: '已调阅' }
const TOOL_LABELS: Record<string, string> = {
  inspect_closeup: '查看局部特写', regenerate_view: '重画参考图', retexture: '重新贴图',
  repair_part: '局部重造与焊接', edit_geometry: '编辑几何', rerun_3d_generation: '重新生成外观参考',
  separate_rings: '独立重建垂环', defer: '保留当前版本，待复核',
  finish: '完成检查', rollback: '回滚版本',
  director: '视觉导演',
}
const STAGE_LABELS = { bone: '审骨阶段（灰模）', skin: '审皮阶段（贴图）', refine: '精修记录' }
const CHECK_LABELS: Record<string, string> = {
  silhouette: '轮廓', attachments: '附件', mouth_cavity: '口沿与内腔', foot_base: '器足',
  front_detail: '正面细纹', side_back: '侧背', seams: '接缝',
}
const CHECK_STATUS = { pass: '通过', minor: '轻微', fail: '待修' }

function ToolStep({ entry }: { entry: ToolTraceEntry }) {
  const images = entry.tripletUrl || entry.closeupUrl
    ? [[entry.closeupUrl, '取证特写'], [entry.tripletUrl, '参考 · 改前 · 改后']]
    : [[entry.imageUrl, TOOL_LABELS[entry.tool] ?? entry.tool]]
  return (
    <li className="rounded-lg border border-ink/10 p-3 text-sm">
      <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
        <strong>{TOOL_LABELS[entry.tool] ?? entry.tool}</strong>
        <span className={'text-xs ' + (entry.stagePassed === false ? 'text-amber-800' : entry.status === 'accepted'
          ? 'text-emerald-800' : entry.status === 'observed' ? 'text-ink-soft' : 'text-amber-800')}>
          {entry.stagePassed === false ? '阶段未通过' : STATUS_LABELS[entry.status]}{entry.version && ' · ' + entry.version}
        </span>
        {entry.inspectCount != null && <span className="text-xs text-ink-soft">取证 {entry.inspectCount} · 修改 {entry.editCount ?? 0}</span>}
      </div>
      {entry.reason && <p className="mt-1 text-ink-soft">{entry.reason}</p>}
      {entry.detail && <p className="text-xs text-ink-soft">{entry.detail}</p>}
      {entry.observation && <p className="mt-1">观察 · {entry.observation}</p>}
      {entry.rootCause && <p className="text-xs text-ink-soft">根因 · {entry.rootCause}</p>}
      {Object.entries(entry.cropGuidance ?? {}).map(([side, { selection: pick }]) => pick && (
        <details key={side} className="mt-2 rounded-md bg-ink/[.04] p-2">
          <summary className="cursor-pointer font-medium">
            {side === 'left' ? '左耳' : '右耳'} · {pick.selected === 'hull' ? '轮廓重建' : '候选 ' + pick.selected}
            {' · '}{({ vision: '视觉模型选择', geometry: '几何择优', single: '仅一项通过' })[pick.source]}
          </summary>
          <p className="my-2">{pick.reason}</p>
          <p className="text-xs text-ink-soft">A 原裁切 · B 耳根曲线精修 · C 紧凑裁切</p>
          {pick.candidates.map(c => <p key={c.id} className="text-xs text-ink-soft">
            {c.id} · 轮廓重合 {(c.silhouette * 100).toFixed(1)}%
            {c.aperture != null && ` · 耳孔重合 ${(c.aperture * 100).toFixed(1)}%`}
          </p>)}
          {pick.rejected.map(c => <p key={c.id} className="text-xs text-amber-800">{c.id} · {c.reason}</p>)}
          {pick.imageUrl && <a href={pick.imageUrl} target="_blank" rel="noreferrer">
            <img loading="lazy" className="mt-2 max-h-80 max-w-full rounded" src={pick.imageUrl} alt="耳模正面、斜侧及侧面比较" />
          </a>}
        </details>
      ))}
      {entry.ringFit?.map(ring => ring.widthRatio != null && ring.photoWidthRatio != null && (
        <p key={ring.side} className="mt-1 text-xs text-ink-soft">
          {ring.side === 'left' ? '左环' : '右环'}环条宽度占外径 · 侧照估算 {(100 * ring.photoWidthRatio).toFixed(1)}%
          {' · '}候选模型 {(100 * ring.widthRatio).toFixed(1)}%
        </p>
      ))}
      {entry.checklist && ['finish', 'defer'].includes(entry.tool) && <p className="mt-1 text-xs text-ink-soft">
        {Object.entries(entry.checklist).map(([key, status]) => `${CHECK_LABELS[key] ?? key} ${CHECK_STATUS[status]}`).join(' · ')}
      </p>}
      {images.map(([url, label]) => url && <a className="mt-2 block" key={label} href={url} target="_blank" rel="noreferrer">
        <span className="text-xs text-ink-soft">{label}</span>
        <img loading="lazy" className="mt-1 max-h-64 max-w-full rounded border border-ink/10 object-contain" src={url} alt={label ?? ''} />
      </a>)}
    </li>
  )
}

export function AgentTrace({ data, canRegenerate, busy, onRegenerate }: {
  data: AgentTaskDetails
  canRegenerate: boolean
  busy: boolean
  onRegenerate: (angle: ReferenceAngle, guidance: string) => void
}) {
  const [redraw, setRedraw] = useState<ReferenceAngle | null>(null)
  const [guidance, setGuidance] = useState('')
  const plan = data.recipe
  const trial = plan?.singlePhotoCheck
  const unverified = ANGLES.filter(angle => {
    if (angle === 'front') return !data.originalImageUrl
    const meta = data.viewMeta?.[angle]
    return meta?.source !== 'real_photo' || meta.role === 'exclude' || meta.consistent === false
  })
  const tools = data.toolTrace ?? []
  const latestReview = [...tools].reverse().find(entry => entry.stagePassed != null)
  const engine = data.resolvedEngine ?? plan?.preferredEngine
  const groups: Array<{ stage: keyof typeof STAGE_LABELS; operationId?: string; entries: ToolTraceEntry[] }> = []
  for (const entry of tools) {
    const stage = entry.stage ?? 'refine'
    const current = groups[groups.length - 1]
    if (current?.stage === stage && current.operationId === entry.operationId) current.entries.push(entry)
    else groups.push({ stage, operationId: entry.operationId, entries: [entry] })
  }
  return (
    <section className="panel mt-5 space-y-5 p-4 sm:p-6" aria-label="VLM 智能体实况">
      <h2 className="font-display text-xl">VLM 智能体实况</h2>
      {latestReview?.stagePassed === false && <div className="space-y-1 rounded-lg border border-amber-700/30 bg-amber-50 p-3 text-sm text-amber-900" role="status">
        <strong>{latestReview.stage === 'bone' ? '白模待复核，已暂停自动贴图' : '外观待复核'} · 保留 {latestReview.version}</strong>
        <p>{latestReview.reason}</p>
        {latestReview.detail && <p>{latestReview.detail}</p>}
      </div>}
      {plan && <div className="space-y-2 rounded-lg border border-gold/25 bg-gold/5 p-3 text-sm">
        <h3 className="font-medium">重建策略 · {plan.vesselType}</h3>
        <p>{SURFACE_LABELS[plan.surfaceClass]} · {ATTACHMENT_LABELS[plan.attachmentType]} · {MOUTH_LABELS[plan.mouthExpected]}
          {plan.hasGoldRim && ' · 描金口沿'}{plan.hasReflection && ' · 检查台面倒影'}</p>
        {plan.condition === 'damaged' && <p className="font-medium text-amber-900">保留实物残损，已停用自动补图、对称规整和附件重造。</p>}
        {plan.preservationNotes && <p>需保留的特征 · {plan.preservationNotes}</p>}
        <p className="text-ink-soft">{plan.reasoning}</p>
        {trial && <div className="border-l-2 border-gold/50 pl-3">
          <p>单图自动核验{trial.angle && ' · 推断' + VIEW_LABELS[trial.angle]} · {trial.reason || '正在核验候选'}</p>
          {trial.originalIoU != null && trial.candidateIoU != null && <p className="text-xs text-ink-soft">
            正面实拍轮廓重合度 · 单图 {(trial.originalIoU * 100).toFixed(1)}% · 补图 {(trial.candidateIoU * 100).toFixed(1)}%
          </p>}
        </div>}
        {!!data.shapeInputAngles?.length && <p>实际建形输入 · {data.shapeInputAngles.map(angle =>
          VIEW_LABELS[angle] + (data.viewMeta?.[angle]?.source === 'ai_inferred' ? '（AI 推断）' :
            unverified.includes(angle) ? '（来源待核实）' : '（实拍）')).join('、')}</p>}
        {!!unverified.length && <p className="text-amber-900">
          {unverified.map(angle => VIEW_LABELS[angle]).join('、')}缺少可核对的实拍。照片中不可见的形状和纹饰均为推断。
        </p>}
        <p className="text-xs text-ink-soft">
          {engine && (ENGINE_LABELS[engine] ?? engine)} · 正面直采 {plan.textureRecipe.front_direct_angle_deg}°
          {' · '}高光抑制 {Math.round(plan.textureRecipe.highlight_suppress * 100)}%
        </p>
      </div>}
      {(data.originalImageUrl || Object.keys(data.multiviewUrls ?? {}).length > 0) && (
        <div>
          <h3 className="mb-2 font-medium">多视角参考</h3>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
            {ANGLES.map((angle) => {
              const meta = data.viewMeta?.[angle]
              const sideEvidence = data.diagnosis?.sideEvidence
              const sideUrl = angle === (sideEvidence?.angle ?? 'right') ? sideEvidence?.originalUrl : undefined
              const url = angle === 'front' ? (data.originalImageUrl ?? data.purifiedImageUrl)
                : (data.multiviewUrls?.[angle] ?? meta?.originalUrl ?? sideUrl)
              const real = angle === 'front' || meta?.source === 'real_photo' || (sideUrl != null && !meta)
              return (
                <figure className="min-w-0 space-y-1.5" key={angle}>
                  {url ? <a href={url} target="_blank" rel="noreferrer">
                    <img loading="lazy" className="aspect-square w-full rounded-lg border border-ink/10 bg-[#f0efeb] object-contain"
                      src={url} alt={VIEW_LABELS[angle] + '参考图'} />
                  </a> : <div className="grid aspect-square place-content-center rounded-lg border border-dashed border-ink/15 text-xs text-ink-soft">暂无参考</div>}
                  <figcaption className="text-xs text-ink-soft">
                    <strong className="text-ink">{VIEW_LABELS[angle]}</strong>
                    {url && (real ? ' · 实拍' : ' · AI 补全')}
                    {meta?.source === 'ai_inferred' && meta.attempts > 0 && <span className="block">生成尝试 {meta.attempts} 次</span>}
                    {meta?.role && meta.role !== 'shape_texture' && <span className="block">{ROLE_LABELS[meta.role]}</span>}
                    {(meta?.consistent === false || (meta?.score != null && meta.score < 70)) && <span className="block text-amber-800">未通过一致性核验</span>}
                    {meta?.score != null && <span className="block">一致性 {Math.round(meta.score)} 分</span>}
                    {meta?.warning && <span className="block text-amber-800">{meta.warning}</span>}
                  </figcaption>
                  {angle !== 'front' && plan?.condition !== 'damaged' && meta?.provider !== 'user_supplied' && !(angle === 'top' && data.resolvedEngine === 'hunyuan_mv_turbo') && !real && canRegenerate && (
                    <button type="button" disabled={busy} className="text-xs text-gold underline disabled:opacity-40"
                      onClick={() => { setRedraw(redraw === angle ? null : angle); setGuidance('') }}>
                      {data.viewOperation?.status === 'processing' && data.viewOperation.angle === angle ? '生成中…' : '重新生成'}
                    </button>
                  )}
                </figure>
              )
            })}
          </div>
        </div>
      )}
      {redraw && (
        <form className="flex flex-wrap items-center gap-2" onSubmit={(event) => {
          event.preventDefault()
          onRegenerate(redraw, guidance.trim())
          setRedraw(null)
        }}>
          <label htmlFor="view-guidance" className="text-sm">{VIEW_LABELS[redraw]}重画要求</label>
          <input id="view-guidance" className="field min-w-36 flex-1" maxLength={400} value={guidance} disabled={busy}
            onChange={(event) => setGuidance(event.target.value)} placeholder="可选，如保持两侧短耳位置一致" />
          <button type="submit" disabled={busy} className="btn-gold">生成参考图</button>
        </form>
      )}
      {groups.map(({ stage, operationId, entries }, index) => (
        <div key={index}>
          <h3 className="mb-2 font-medium">{operationId && '精修 · '}{STAGE_LABELS[stage]}</h3>
          <ol className="space-y-2">{entries.map((entry, step) => <ToolStep key={step} entry={entry} />)}</ol>
        </div>
      ))}
      {!!data.agentTrace?.length && <details className="border-t border-ink/10 pt-3 text-sm">
        <summary className="cursor-pointer">生成过程</summary>
        <ul className="mt-2 space-y-2 text-ink-soft">
          {data.agentTrace.map((step, index) => <li key={index}>
            <strong className="text-ink">{step.stage}</strong> · {step.summary}
            {step.warnings?.map((warning) => <p key={warning} className="text-amber-800">{warning}</p>)}
          </li>)}
        </ul>
      </details>}
    </section>
  )
}

const SOURCE_LABELS = { baseline: '原图直出', initial: '初版', imported: '外部 GLB', texture: '角向重贴图', 'side-calibrated': '侧图校准', auto: '自动返工', fast: '几何快修', deep: '定向重绘', directed: '导演精修', 'skin-initial': '初始贴图' }
const SCORE_LABELS = { geometry: '几何', 'geometry-vision': '联合' }

function VersionCompare({ left, right }: { left: AgentVersion; right: AgentVersion }) {
  const sync = useRef<SynchronizedOrbit | null>(null)
  const [panMode, setPanMode] = useState(false)
  return (
    <div className="space-y-4">
      <button type="button" aria-pressed={panMode} onClick={() => setPanMode(!panMode)}
        title="开启后，用鼠标左键或单指拖动任一模型，两侧同步平移"
        className="btn-ghost !min-h-9 !px-3 !py-1 !text-xs aria-pressed:!border-gold aria-pressed:!bg-gold/20">
        {panMode ? '同步平移中' : '同步平移'}
      </button>
      <div className="grid grid-cols-2 gap-2 sm:gap-4">
        {[left, right].map((version) => (
          <div key={version.id} className="min-w-0 overflow-hidden rounded-lg border border-ink/10">
            <div className="flex flex-wrap justify-between gap-2 border-b border-ink/10 bg-ivory/60 px-3 py-2 text-xs">
              <span>{version.id} · {SOURCE_LABELS[version.source]}</span>
            </div>
            <div className="h-44 bg-ivory/30 sm:h-72">
              <ModelCompareViewer url={version.modelUrl} sync={sync} panMode={panMode} />
            </div>
          </div>
        ))}
      </div>
      <p className="text-sm text-ink-soft">{right.instruction ?? right.reviewNote ?? right.assessment.defects[0] ?? SOURCE_LABELS[right.source]}</p>
    </div>
  )
}

export function AgentVersions({
  data, ready, visionReady, selectedVersion, switching, onSelectVersion, onRefine, onCancel,
}: {
  data: AgentTaskDetails
  ready: boolean
  visionReady: boolean
  selectedVersion?: string
  switching: boolean
  onSelectVersion: (version: string) => void
  onRefine: (instruction: string, base: string) => void
  onCancel: () => void
}) {
  const versions = data.versions ?? []
  const latest = versions[versions.length - 1]
  const [compare, setCompare] = useState(false)
  const [pair, setPair] = useState<{ anchor: string; left: string; right: string } | null>(null)
  const [instruction, setInstruction] = useState('')
  const chosen = versions.find((entry) => entry.id === selectedVersion)
    ?? versions.find((entry) => entry.id === data.currentVersion) ?? latest
  if (!chosen) return null
  const before = versions.find((entry) => entry.id === chosen.parentId) ?? versions[0]
  const anchor = `${data.currentVersion}/${chosen.id}`
  const defaults = before.id === chosen.id ? [chosen, versions[1]] : [before, chosen]
  const left = (pair?.anchor === anchor ? versions.find((entry) => entry.id === pair.left) : undefined) ?? defaults[0]
  const right = (pair?.anchor === anchor ? versions.find((entry) => entry.id === pair.right) : undefined) ?? defaults[1]
  const busy = data.refinement?.status === 'processing'
  const assessment = chosen.assessment
  const mouth = assessment.measurements
  return (
    <section className="panel mt-5 space-y-4 p-4 sm:p-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-display text-xl">模型版本与质检</h2>
        {versions.length > 1 && (
          <button type="button" className="btn-ghost !min-h-8 !px-3 !py-1 text-xs"
            aria-expanded={compare} onClick={() => { setPair(null); setCompare(!compare) }}>
            {compare ? '收起对比' : '同步旋转对比'}
          </button>
        )}
      </div>
      {data.importStats && (
        <div className="rounded-lg border border-ink/10 p-3 text-sm text-ink-soft" aria-label="导入轻量化结果">
          <p>原文件 → v1 浏览模型</p>
          <p>{(data.importStats.sourceBytes / 1024 ** 2).toFixed(2)} → {(data.importStats.browseBytes / 1024 ** 2).toFixed(2)} MiB</p>
          <p>{data.importStats.sourceFaces.toLocaleString('zh-CN')} → {data.importStats.browseFaces.toLocaleString('zh-CN')} 面</p>
          <p>焊接重合顶点后 {data.importStats.sourceWatertight ? '水密' : '非水密'} → {data.importStats.browseWatertight ? '水密' : '非水密'}</p>
          {data.importStats.sourceIndexedWatertight === false && data.importStats.sourceWatertight && (
            <p className="text-xs">原文件直接按索引检查会显示非水密，焊接贴图接缝处的重合顶点后闭合。</p>
          )}
        </div>
      )}
      <div className="flex flex-wrap gap-2">
        {versions.map((entry) => (
          <button type="button" key={entry.id} aria-pressed={chosen.id === entry.id} disabled={switching || !ready}
            onClick={() => onSelectVersion(entry.id)}
            className={`rounded-lg border px-3 py-2 text-left text-xs ${chosen.id === entry.id ? 'border-gold bg-gold/10' : 'border-ink/15'}`}>
            <strong className="block">{entry.id} · {SOURCE_LABELS[entry.source]}{entry.id === data.currentVersion && ' · 当前'}</strong>
            <span className="mt-1 block tabular-nums text-ink-soft">{SCORE_LABELS[entry.assessment.basis]} {entry.assessment.score.toFixed(1)} 分{entry.parentId && ` · 来自 ${entry.parentId}`}</span>
          </button>
        ))}
      </div>
      <div className="space-y-2 text-sm text-ink-soft">
        {chosen.reviewNote && <p className="text-amber-800">{chosen.reviewNote}</p>}
        {chosen.sideCalibration && <p>侧图目标 {chosen.sideCalibration.target.toFixed(2)} · 腹部由 {chosen.sideCalibration.before.toFixed(2)} 校准至 {chosen.sideCalibration.after.toFixed(2)}</p>}
        {chosen.roundRegularization && <p>肩部圆度误差 {(chosen.roundRegularization.before.shoulderRoundError * 100).toFixed(1)}%
          {' → '}{(chosen.roundRegularization.after.shoulderRoundError * 100).toFixed(1)}%</p>}
        {chosen.instruction && <p>修改要求「{chosen.instruction}」</p>}
        {!!assessment.defects.length && <ul className="list-disc space-y-1 pl-5">{assessment.defects.map((defect, index) => <li key={index}>{defect}</li>)}</ul>}
        {chosen.topViewUrl && (
          <figure className="max-w-60 space-y-2">
            <figcaption className="font-medium text-ink">TOP 俯视图</figcaption>
            <a href={chosen.topViewUrl} target="_blank" rel="noreferrer">
              <img src={chosen.topViewUrl} alt={`${chosen.id} TOP 瓶口俯视图`} className="w-full rounded border border-ink/10" />
            </a>
            {mouth.mouthState && <p>器口 {MOUTH_LABELS[mouth.mouthState]}</p>}
            {mouth.cavityDepthRatio != null && <p>开口深度比 {mouth.cavityDepthRatio.toFixed(2)}</p>}
            {mouth.cavitySaturationRatio != null && <p>内腔高饱和面积 {(mouth.cavitySaturationRatio * 100).toFixed(1)}%</p>}
          </figure>
        )}
        <div className="flex flex-wrap gap-3">
          <a href={chosen.modelUrl} download={`${chosen.id}.glb`} className="text-gold underline">下载 {chosen.id} 模型</a>
          <a href={chosen.renderUrl} target="_blank" rel="noreferrer" className="text-gold underline">查看六视图</a>
        </div>
      </div>
      {compare && left && right && left.id !== right.id && (
        <div className="space-y-3">
          <div className="grid grid-cols-2 gap-3 text-sm">
            <label className="min-w-0">左侧版本
              <select className="field mt-1 w-full" value={left.id}
                onChange={(event) => setPair({ anchor, left: event.target.value, right: right.id })}>
                {versions.map((entry) => <option key={entry.id} value={entry.id} disabled={entry.id === right.id}>{entry.id} · {SOURCE_LABELS[entry.source]}</option>)}
              </select>
            </label>
            <label className="min-w-0">右侧版本
              <select className="field mt-1 w-full" value={right.id}
                onChange={(event) => setPair({ anchor, left: left.id, right: event.target.value })}>
                {versions.map((entry) => <option key={entry.id} value={entry.id} disabled={entry.id === left.id}>{entry.id} · {SOURCE_LABELS[entry.source]}</option>)}
              </select>
            </label>
          </div>
          <VersionCompare key={`${left.id}/${right.id}`} left={left} right={right} />
        </div>
      )}
      {ready && (
        <form id="agent-refine-assistant" onSubmit={(event) => { event.preventDefault(); if (instruction.trim().length >= 2) onRefine(instruction.trim(), chosen.id) }}
          className="scroll-mt-24 space-y-3 border-t border-ink/10 pt-4">
          <h3 className="font-display text-lg">AI 精修助手</h3>
          <div className="flex flex-wrap items-end gap-2">
            <textarea aria-label="精修指令" className="min-w-48 flex-1 rounded border border-ink/20 bg-transparent px-3 py-2 text-sm"
              placeholder="描述要调整的纹饰、釉质、侧背面、口沿或耳部" maxLength={400} value={instruction} disabled={busy || !visionReady}
              onChange={(event) => setInstruction(event.target.value)} />
            <button type="submit" disabled={!visionReady || switching || busy || instruction.trim().length < 2}
              className="btn-gold disabled:opacity-45">交给视觉导演</button>
          </div>
          {!visionReady && <p className="text-xs text-ink-soft">配置 VLM 视觉导演后可使用自然语言精修。</p>}
          {busy && (
            <div className="flex flex-wrap items-center gap-3 text-sm" role="status">
              <span>{data.refinement?.stage ?? '精修中'}</span>
              <progress aria-label="精修进度" value={data.refinement?.progress ?? 0} max={100} className="accent-gold" />
              <button type="button" onClick={onCancel} className="text-gold underline">取消精修</button>
            </div>
          )}
          {data.refinement?.error && <p role="alert" className="text-sm text-red-700">{data.refinement.error}</p>}
        </form>
      )}
    </section>
  )
}
