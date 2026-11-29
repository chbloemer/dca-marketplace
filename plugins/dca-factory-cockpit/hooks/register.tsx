import { atom, read, update } from 'claude-code'
import type { EngineInterface, HookStream, ProcessSpawnChunk, ProcessSpawnResult, Register, RenderElement, RenderInput } from 'claude-code'

import type { Action, Cockpit, DecisionRecord, Detail, EpicView, FactoryStatus, Glance, JournalEvent, Row, Rule, RulesView, SpecContext, SpecDelta, SpecView, StageOutput, StoryView, Tab, Topic, WishEntry, WishStep, WishView, Worker } from '../types'
import { C, COL, MARK_COLOR, MARK_GLYPH, applyPalette, components, epicCells, fmt, outcomeCell, type Cell, type Phase } from './components'
import { appendLines, clock, createLatch, day, exitWord, factoryNote, gateBy, glanceId, glanceText, isHistory, isRefusal, isShownProcess, keepRefresh, moment, parseJournal, rowSignature, seenOf, signalFields, sinceSeen, stagesOf, touchesFactory, waitingCount, waitPress, claimNeedsPerson, type RefreshWish, type Seen } from './parse'

// The cockpit over the whole product flow: describe beside the cycle discover, backlog, run, decide, delivered.
// It shows what factory.sh and the project's files hold and decides nothing; a press either sends the
// matching command into this session or starts the runner — both are the person's act. How things look lives in
// components.tsx; this file reads, acts and arranges.
const PANE = 'factory-cockpit'
// an epic's press keeps the key its kind of request had: the views' tests and the person's muscle memory find it
const EPIC_PRESS: Record<string, string> = { stories: 'stories', release: 'release-all', journey: 'guard-epic' }
const STATUS_MS = 20_000
const LIVE_MS = 5_000
// the lines the decide tab gives its open findings and its answered records: each line of a table costs a node per
// cell and per bar, and the engine refuses a pane of more than 20000 nodes
const FINDING_LINES = 160
const ANSWERED_LINES = 40

const cockpit = atom({ plugin: 'dca-factory-cockpit', key: 'cockpit' } as const, null)
const storyView = atom({ plugin: 'dca-factory-cockpit', key: 'story' } as const, null as StoryView | null)
const epicView = atom({ plugin: 'dca-factory-cockpit', key: 'epicView' } as const, null as EpicView | null)
// a wish's step, in a word and a mark — as the factory names its state
const STEP_WORD: Record<string, string> = { done: 'done', ran: 'ran', running: 'running', waiting: 'asks you', next: 'next', now: 'your turn' }
const STEP_MARK: Record<string, string> = { done: '✓', ran: '✓', running: '▶', waiting: '?', next: '·', now: '→' }
const wishView = atom({ plugin: 'dca-factory-cockpit', key: 'wishView' } as const, null as WishView | null)
const tab = atom({ plugin: 'dca-factory-cockpit', key: 'tab' } as const, 'backlog' as Tab)
const detail = atom({ plugin: 'dca-factory-cockpit', key: 'detail' } as const, null as Detail | null)
const fileText = atom({ plugin: 'dca-factory-cockpit', key: 'fileText' } as const, '')
const outputLines = atom({ plugin: 'dca-factory-cockpit', key: 'outputLines' } as const, [] as string[])
// what the spec will say once the open acceptance's story is delivered — read when the record opens
const specDelta = atom({ plugin: 'dca-factory-cockpit', key: 'specDelta' } as const, null as SpecDelta | null)
// the factory's rulebook, read when the tab opens — the rules change with the pipeline, not with a run
const rulesView = atom({ plugin: 'dca-factory-cockpit', key: 'rules' } as const, null as RulesView | null)
// what holds, read when the tab opens — it changes with a delivered story, not with a run
const specView = atom({ plugin: 'dca-factory-cockpit', key: 'spec' } as const, null as SpecView | null)
const ruleKind = atom({ plugin: 'dca-factory-cockpit', key: 'ruleKind' } as const, 'story')
const told = atom({ plugin: 'dca-factory-cockpit', key: 'told' } as const, '')
const glances = atom({ plugin: 'dca-factory-cockpit', key: 'glances' } as const, {} as Record<string, Glance>)

// Discover, the inflow that fills the backlog, then the cycle every story turns through; Describe sits before them with
// set up and update — written once, changed when things move —, Rules beside them to look up.
const INFLOW: { id: Tab; label: string; key: string }[] = [{ id: 'discover', label: 'Discover', key: '1' }]
const CYCLE: { id: Tab; label: string; key: string }[] = [
  { id: 'backlog', label: 'Backlog', key: '2' },
  { id: 'run', label: 'Run', key: '3' },
  { id: 'decide', label: 'Decide', key: '4' },
  { id: 'delivered', label: 'Delivered', key: '5' },
]

// ---------------------------------------------------------------- reading the factory

// The factory's own views are the source: status, one story and decisions as JSON from factory.sh.
// The files read directly are the append-only journals and the hand-overs, never a state the factory computes.
const RUNNER = '.agents/factory/factory.sh'
const RUNS = '.dca-factory/runs'
// What proves a story's work — journal, diff, the tools' output — beside the run folder, written by the gate and the runner.
const EVIDENCE = '.dca-factory/evidence'

async function factoryJson<T>($: EngineInterface, root: string, args: string[]): Promise<T | null> {
  const ran = await $.process.run(['bash', `${root}/${RUNNER}`, ...args], { cwd: root, timeoutMs: 60_000 })
  if (ran.exitCode !== 0) return null
  try {
    return JSON.parse(ran.stdout) as T
  } catch {
    return null
  }
}

// The newest stage's output, one line per tool call: `factory.sh follow` renders it, the cockpit only shows it.
async function loadStage($: EngineInterface, root: string, status: FactoryStatus): Promise<StageOutput | null> {
  if (status.running.length === 0) return null
  const stage = await factoryJson<StageOutput>($, root, ['follow', '--once', '--format', 'json', '--lines', '60'])
  return stage && Array.isArray(stage.lines) && stage.stage ? stage : null
}

async function readText($: EngineInterface, path: string): Promise<string> {
  return $.fs.read(path).catch(() => '')
}

async function loadJournal($: EngineInterface, root: string, story: string): Promise<JournalEvent[]> {
  // a story not delivered keeps its journal in the ignored running file; the committed one once it is delivered
  const running = await readText($, `${root}/${EVIDENCE}/${story}/journal.running.tsv`)
  return parseJournal(running || await readText($, `${root}/${EVIDENCE}/${story}/journal.tsv`))
}

// The hand-overs, and the story's diff once the gate has produced it.
const DIFF = 'story.diff'
const handoverPath = (root: string, story: string, file: string) =>
  `${root}/${file === DIFF ? EVIDENCE : RUNS}/${story}/${file}`

async function handovers($: EngineInterface, root: string, story: string): Promise<string[]> {
  const files = (await $.fs.list(`${root}/${RUNS}/${story}`).catch(() => []))
    .filter(entry => entry.kind === 'file' && entry.name.endsWith('.md') && !entry.name.startsWith('.'))
    .map(entry => entry.name)
  const hasDiff = await $.fs.exists(`${root}/${EVIDENCE}/${story}/story.diff`).catch(() => false)
  return hasDiff ? [...files, DIFF] : files
}

// The processes a story ran, from the names of their outputs (`builder.085007.out` → builder), oldest first.
async function outputs($: EngineInterface, root: string, story: string): Promise<string[]> {
  const entries = (await $.fs.list(`${root}/${EVIDENCE}/${story}`).catch(() => []))
    .filter(entry => entry.kind === 'file' && entry.name.endsWith('.out'))
    .sort((a, b) => a.mtimeMs - b.mtimeMs)
  return [...new Set(entries.map(entry => entry.name.split('.')[0] ?? entry.name))]
}

// A story's journal and hand-overs are read again only when its row changed — state, stage, pass, delivery — or
// while a stage of it runs; the rest comes from here.
const perStory = new Map<string, { signature: string; journal: JournalEvent[]; handovers: string[]; outputs: string[] }>()

async function loadStories($: EngineInterface, root: string, status: FactoryStatus): Promise<Pick<Cockpit, 'journals' | 'handovers' | 'outputs'>> {
  const moving = new Set(status.running.map(running => running.story))
  const stale = status.rows.filter(row => moving.has(row.story) || perStory.get(row.story)?.signature !== rowSignature(row))
  const fresh = await Promise.all(
    stale.map(async row => [row, await loadJournal($, root, row.story), await handovers($, root, row.story), await outputs($, root, row.story)] as const),
  )
  for (const [row, journal, files, ran] of fresh) perStory.set(row.story, { signature: rowSignature(row), journal, handovers: files, outputs: ran })
  for (const id of [...perStory.keys()]) if (!status.rows.some(row => row.story === id)) perStory.delete(id)
  return {
    journals: Object.fromEntries(status.rows.map(row => [row.story, perStory.get(row.story)?.journal ?? []])),
    handovers: Object.fromEntries(status.rows.map(row => [row.story, perStory.get(row.story)?.handovers ?? []])),
    outputs: Object.fromEntries(status.rows.map(row => [row.story, perStory.get(row.story)?.outputs ?? []])),
  }
}

// The whole cockpit: status, decisions, discovery and the stories. With the pane closed only the status is read
// — it feeds the status line — and the rest stands as it was.
async function loadCockpit($: EngineInterface, before: Cockpit | null, isPaneOpen: boolean): Promise<Cockpit | null> {
  const root = await $.session.root()
  if (!(await $.fs.exists(`${root}/${RUNNER}`))) return null

  if (before && !isPaneOpen) {
    const status = await factoryJson<FactoryStatus>($, root, ['status', '--format', 'json', '--live'])
    if (!status) return before
    return { ...before, status, project: status.project, ...(await loadStories($, root, status)), stage: null, updatedAt: await $.clock.now() }
  }

  const [status, decisions, discovery, requests] = await Promise.all([
    factoryJson<FactoryStatus>($, root, ['status', '--format', 'json', '--live']),
    factoryJson<{ records?: DecisionRecord[] }>($, root, ['decisions', '--format', 'json']),
    factoryJson<{ topics?: Topic[] }>($, root, ['discover', '--list', '--format', 'json']),
    factoryJson<{ wishes?: WishEntry[] }>($, root, ['requests', '--format', 'json']),
  ])
  if (!status) return null

  return {
    root,
    project: status.project,
    status,
    decisions: decisions?.records ?? [],
    topics: discovery?.topics ?? [],
    wishes: requests?.wishes ?? [],
    isBehind: !status.description || !discovery,
    ...(await loadStories($, root, status)),
    stage: await loadStage($, root, status),
    updatedAt: await $.clock.now(),
  }
}

async function paneIsOpen($: EngineInterface): Promise<boolean> {
  return $.ui
    .panes()
    .then(panes => panes.some(pane => pane.id === PANE))
    .catch(() => true)
}

// While a stage runs only what moves is read again: the status and the running stories' journals.
async function loadLive($: EngineInterface, before: Cockpit): Promise<Cockpit> {
  const status = await factoryJson<FactoryStatus>($, before.root, ['status', '--format', 'json', '--live'])
  if (!status) return before
  const moving = status.running.map(running => running.story)
  const journals = await Promise.all(moving.map(id => loadJournal($, before.root, id)))
  return {
    ...before,
    status,
    journals: { ...before.journals, ...Object.fromEntries(moving.map((id, index) => [id, journals[index] ?? []])) },
    stage: await loadStage($, before.root, status),
    updatedAt: await $.clock.now(),
  }
}

async function loadStory($: EngineInterface, root: string, id: string): Promise<StoryView | null> {
  const view = await factoryJson<StoryView>($, root, ['status', '--story', id, '--format', 'json', '--live'])
  return view && view.story === id && typeof view.stages === 'object' && Array.isArray(view.passes) ? view : null
}

// One epic as the factory reads it: its fields, its own text, its stories newest first (dca-factory 0.87.0); null on
// an older pipeline, whose epic view keeps to what the status says.
// One wish as its thread — the factory's view, read again with each look while it is open (dca-factory 0.228.0).
async function loadWish($: EngineInterface, root: string, id: string): Promise<WishView | null> {
  return factoryJson<WishView>($, root, ['requests', '--wish', id, '--format', 'json'])
}

async function loadEpic($: EngineInterface, root: string, id: string): Promise<EpicView | null> {
  const view = await factoryJson<EpicView>($, root, ['status', '--epic', id, '--format', 'json'])
  return view && view.epic === id && Array.isArray(view.rows) ? view : null
}

// ---------------------------------------------------------------- the worker

// The worker is factory.sh run, started by the person's press and nothing else. It runs as a child of
// this module: a reload of the mod or the end of the session ends it, and the runner gives its claim back.
const worker = atom({ plugin: 'dca-factory-cockpit', key: 'worker' } as const, {
  state: 'idle',
  label: '',
  startedAt: 0,
  code: null,
  isStopped: false,
  lines: [],
} as Worker)

const KEEP_LINES = 200
// The latch is taken before the first await, so two presses in one breath start one worker, never two.
const starting = createLatch()
let child: HookStream<ProcessSpawnChunk, ProcessSpawnResult> | null = null
let isStopping = false

function isRunning(): boolean {
  return starting.isHeld()
}

async function startWorker($: EngineInterface, label: string, args: string[], onEnd: () => void): Promise<void> {
  if (!starting.take()) return
  isStopping = false

  try {
    const root = await $.session.root()
    const startedAt = await $.clock.now()
    await update($, worker, (): Worker => ({ state: 'running', label, startedAt, code: null, isStopped: false, lines: [`$ factory.sh ${args.join(' ')}`] }))

    // The runner refuses to start inside an agent session unless told it is deliberate; a press is.
    child = $.process.spawn({
      argv: ['bash', `${root}/${RUNNER}`, ...args],
      cwd: root,
      env: { FACTORY_ALLOW_NESTED: '1' },
    })
  } catch (error) {
    starting.release()
    child = null
    await update($, worker, (now): Worker => ({ ...now, state: 'ended', code: null, lines: appendLines(now.lines, `\n${String(error)}`, KEEP_LINES) }))
    return
  }
  const stream = child

  void (async () => {
    let code: number | null = null
    try {
      for await (const piece of stream) {
        await update($, worker, now => ({ ...now, lines: appendLines(now.lines, piece.text, KEEP_LINES) }))
      }
      // a stream the cockpit closed has no result to wait for
      if (!isStopping) code = (await stream.result).code
    } catch (error) {
      if (!isStopping) await update($, worker, now => ({ ...now, lines: appendLines(now.lines, `\n${String(error)}`, KEEP_LINES) }))
    } finally {
      child = null
      starting.release()
      await update($, worker, (now): Worker => ({ ...now, state: 'ended', code, isStopped: isStopping }))
      onEnd()
    }
  })()
}

async function stopWorker($: EngineInterface): Promise<void> {
  const running = child
  if (!running) return
  isStopping = true
  await update($, worker, now => ({ ...now, lines: appendLines(now.lines, '\n— stopped from the cockpit —', KEEP_LINES) }))
  await running.return(undefined as never).catch(() => undefined)
}

// ---------------------------------------------------------------- loading and acting

// One refresh runs at a time; one that arrives meanwhile is kept and served once after it, so what a skill wrote
// during a poll shows at the poll's end, not at the next one.
let isLoading = false
let pending: RefreshWish | null = null

async function refresh($: EngineInterface, isQuiet = false, isLive = false): Promise<void> {
  if (isLoading) {
    pending = keepRefresh(pending, isQuiet, isLive)
    return
  }
  isLoading = true
  try {
    await load($, isQuiet, isLive)
    while (pending) {
      const next = pending
      pending = null
      await load($, next.isQuiet, next.isLive)
    }
  } finally {
    isLoading = false
  }
}

async function load($: EngineInterface, isQuiet: boolean, isLive: boolean): Promise<void> {
  const before = await read($, cockpit)
  const now =
    isLive && before ? await loadLive($, before).catch(() => before) : await loadCockpit($, before, await paneIsOpen($)).catch(() => before)
  await update($, cockpit, () => now)
  const open = await read($, detail)
  if (now && open?.kind === 'story') {
    const view = await loadStory($, now.root, open.id).catch(() => null)
    await update($, storyView, () => view)
  }
  if (now && open?.kind === 'epic') {
    const view = await loadEpic($, now.root, open.epic).catch(() => null)
    await update($, epicView, () => view)
  }
  if (open?.kind === 'file') await readFile($, open.path)
  if (now && open?.kind === 'output') await readOutput($, now.root, open.story, open.process)
  if (!now) {
    $.ui.status(undefined)
    return
  }
  if (!isQuiet && before) announce($, before, now)
  await remember($, now)
  const running = now.status.running[0]
  const waiting = now.status.waiting[0]
  $.ui.status(
    waiting
      ? `factory: waits for you — ${waiting.story} ${waiting.what}`
      : running
        ? `factory: ${running.story} · ${running.stage}${running.part ? ` · ${running.part}` : ''}`
        : `factory: ${now.status.next.text}`,
  )
}

// What moved since this project's last session, said once as the first reading lands; then what this one sees, kept
// for the next. A reload says nothing again: what was kept is what it sees.
let hasGreeted = false
async function remember($: EngineInterface, now: Cockpit): Promise<void> {
  const key = `seen:${now.root}`
  if (!hasGreeted) {
    hasGreeted = true
    const seen = (await $.store.get(key).catch(() => undefined)) as Seen | undefined
    const line = seen ? sinceSeen(seen, now.status) : null
    if (line) $.ui.toast(line)
  }
  await $.store.set(key, seenOf(now.status, new Date(await $.clock.now()).toISOString())).catch(() => undefined)
}

// What changed since the last look: a stage started, a gate refused, a story delivered, a new question.
function announce($: EngineInterface, before: Cockpit, now: Cockpit): void {
  for (const [story, events] of Object.entries(now.journals)) {
    for (const event of events.slice(before.journals[story]?.length ?? events.length)) {
      if (event.kind === 'stage-start') $.ui.toast(`factory: ${story} — ${event.stage} started`)
      if (isRefusal(event)) $.ui.toast(`factory: ${story} — ${event.stage} gate refused`)
    }
  }
  for (const row of now.status.rows) {
    const old = before.status.rows.find(one => one.story === row.story)
    if (old && !old.done && row.done) $.ui.toast(`factory: ${row.story} delivered`)
  }
  for (const wait of now.status.waiting) {
    if (!before.status.waiting.some(one => one.story === wait.story && one.what === wait.what)) {
      $.ui.toast(`factory: waits for you — ${wait.story} ${wait.what}`)
    }
  }
}

// A mod may not submit a text that begins with "/" — the host refuses it; a skill's slash command runs through
// $.command.run as if the person typed it, queued until the session is idle. Its name is looked up in the
// session's own list, so a plugin skill is found under its short name (`dca-describe`) or its full one
// (`dca-core:dca-describe`). Whatever happens, the person sees it: a toast when sent, the prompt box when not.
function send($: EngineInterface, text: string): void {
  const [head = '', ...words] = text.trim().split(' ')
  const args = words.join(' ').trim()
  void (async () => {
    try {
      if (!head.startsWith('/')) {
        await $.prompt.submit({ text, asUser: true })
      } else {
        const wanted = head.slice(1)
        const names = (await $.command.list()).map(command => command.name)
        const name = names.find(one => one === wanted) ?? names.find(one => one.endsWith(`:${wanted}`))
        if (!name) throw new Error(`no command /${wanted} in this session`)
        $.ui.toast(`factory: sent /${name}${args ? ` ${args}` : ''}`)
        await $.command.run({ command: name, args })
      }
    } catch (error) {
      $.ui.toast(`factory: could not send (${String(error)}) — it is in the prompt, press Enter`)
      await $.prompt.fill({ text }).catch(() => undefined)
    }
  })()
}

// A press: where the factory can settle it at once (an acceptance, an option for a request's own question, the release of
// a questioned draft), `factory.sh request … --settle` writes and commits it without a model; where it cannot (exit 3),
// the skill goes into this session as before. The factory decides which — the view only hands over its action.
function press($: EngineInterface, action: Action): void {
  const request = action.request
  if (!request || request.open === 'words') {
    send($, action.skill)
    return
  }
  const fields = Object.entries(request.fields ?? {}).flatMap(([key, value]) => (value ? [`--${key}`, value] : []))
  void (async () => {
    const root = await $.session.root()
    const ran = await $.process
      .run(['bash', `${root}/${RUNNER}`, 'request', request.kind, ...fields, ...(request.words ? [request.words] : []), '--settle', '--format', 'json'], {
        cwd: root,
        timeoutMs: 60_000,
      })
      .catch(() => null)
    if (ran?.exitCode === 3 || !ran) {
      send($, action.skill)
      return
    }
    if (ran.exitCode === 0) {
      const done = (() => {
        try {
          return JSON.parse(ran.stdout) as { settled?: boolean; commit?: string }
        } catch {
          return {}
        }
      })()
      $.ui.toast(done.settled ? `factory: ${action.label ?? request.kind} — done${done.commit ? `, committed ${done.commit}` : ''}` : `factory: ${ran.stdout.trim()}`)
    } else {
      $.ui.toast(`factory: ${(ran.stderr || ran.stdout).trim().split('\n').pop() ?? `exit ${ran.exitCode}`}`)
    }
    void refresh($, true)
  })()
}

// A description file opened for the person's own hand, in the editor the system names for it.
async function editFile($: EngineInterface, path: string): Promise<void> {
  const opened = await $.process.run(['open', path]).catch(() => null)
  if (opened?.exitCode === 0) {
    $.ui.toast(`factory: opened ${path.split('/').pop()} in the editor`)
    return
  }
  const fallback = await $.process.run(['xdg-open', path]).catch(() => null)
  $.ui.toast(fallback?.exitCode === 0 ? `factory: opened ${path.split('/').pop()} in the editor` : `factory: no editor could open ${path}`)
}

async function showDetail($: EngineInterface, next: Detail): Promise<void> {
  if (next.kind === 'epic') await update($, epicView, () => null)
  if (next.kind === 'wish') await update($, wishView, () => null)
  await update($, detail, () => next)
  const now = await read($, cockpit)
  if (now && next.kind === 'wish') {
    const view = await loadWish($, now.root, next.id).catch(() => null)
    await update($, wishView, () => view)
  }
  if (now && next.kind === 'epic') {
    const view = await loadEpic($, now.root, next.epic).catch(() => null)
    await update($, epicView, () => view)
  }
}

async function showTab($: EngineInterface, id: Tab): Promise<void> {
  await update($, detail, () => null)
  await update($, tab, () => id)
  if (id === 'describe' || id === 'spec') {
    const root = await $.session.root()
    const view = await factoryJson<SpecView>($, root, ['spec', '--format', 'json', '--health']).catch(() => null)
    await update($, specView, () => (view && Array.isArray(view.contexts) ? view : null))
  }
  if (id === 'rules' && !(await read($, rulesView))) {
    const root = await $.session.root()
    const view = await factoryJson<RulesView>($, root, ['rules', '--format', 'json']).catch(() => null)
    await update($, rulesView, () => (view && Array.isArray(view.rules) ? view : null))
  }
}

async function openStory($: EngineInterface, id: string, pane?: 'story' | 'pipeline'): Promise<void> {
  await update($, storyView, () => null)
  await update($, detail, () => ({ kind: 'story', id, ...(pane ? { pane } : {}) }) as Detail)
  const now = await read($, cockpit)
  if (now) {
    const view = await loadStory($, now.root, id).catch(() => null)
    await update($, storyView, () => view)
  }
}

// A file is read when it opens and again on every refresh, so a report or a hand-over a skill rewrites shows as it
// stands now.
async function readFile($: EngineInterface, path: string): Promise<void> {
  const text = await $.fs.read(path).catch(() => '(not readable)')
  await update($, fileText, () => (text.length > 30_000 ? `${text.slice(0, 30_000)}\n\n…` : text))
}

// One process's output as `factory.sh follow` renders it — read when it opens and on every refresh, so a running
// stage keeps growing here.
async function readOutput($: EngineInterface, root: string, story: string, process: string): Promise<void> {
  const shown = await factoryJson<{ lines?: string[] }>($, root, ['follow', '--story', story, '--process', process, '--once', '--lines', '0', '--format', 'json'])
  await update($, outputLines, () => shown?.lines ?? ['This project\'s pipeline cannot show one process yet — `factory.sh follow --process` came with dca-factory 0.64.2; /factory-update brings it.'])
}

async function openOutput($: EngineInterface, root: string, story: string, process: string, back: Detail | null): Promise<void> {
  await readOutput($, root, story, process)
  await update($, detail, () => ({ kind: 'output', story, process, back }) as Detail)
}

async function openFile($: EngineInterface, path: string, title: string, back: Detail | null): Promise<void> {
  await update($, specDelta, () => null)
  await readFile($, path)
  await update($, detail, () => ({ kind: 'file', path, title, back }) as Detail)
}

// A decision record; an acceptance brings what the spec will say beside it — a person accepts the spec, not only the story.
async function openRecord($: EngineInterface, root: string, record: DecisionRecord, back: Detail | null): Promise<void> {
  await openFile($, `${root}/${record.path}`, record.id, back)
  if (record.kind === 'acceptance') {
    const delta = await factoryJson<SpecDelta>($, root, ['spec-delta', record.story, '--format', 'json'])
    await update($, specDelta, () => delta)
  }
}

// The pane opened on a view: the band's way in and the command's. With the pane closed only the status was read, so
// the rest is read behind it.
async function showPane($: EngineInterface, show: () => Promise<unknown>): Promise<void> {
  await show()
  void refresh($, true)
  await $.ui.open({ id: PANE, title: 'Factory cockpit', focus: true })
}

async function runWorker($: EngineInterface, label: string, args: string[]): Promise<void> {
  await update($, tab, () => 'run' as Tab)
  await update($, detail, () => null)
  await startWorker($, label, args, () => {
    void (async () => {
      const ended = await read($, worker)
      $.ui.toast(`factory: worker ${exitWord(ended.code, ended.isStopped)}`)
      await refresh($, true)
    })()
  })
}

// ---------------------------------------------------------------- hooks

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    await $.command.register({ name: 'factory-cockpit', description: 'The product flow as a cockpit: describe beside the cycle discover, backlog, run, decide, delivered — `status` prints where it stands, `close` closes it' })
    await $.tool.register({
      name: TOOL,
      description:
        "The project's dca-factory as JSON, read by factory.sh — read-only, no shell. Without input: what runs, what waits for the person, what comes next, the queue, the epics and the totals; `full: true` adds every story, finding and claim. `story`: one story's detail (its sections, criteria, stages, passes); `epic`: one epic with its stories; `decisions: true`: the decision records. Use it instead of running factory.sh status through Bash.",
      inputSchema: {
        type: 'object',
        properties: {
          story: { type: 'string', description: 'a story id' },
          epic: { type: 'string', description: 'an epic id' },
          decisions: { type: 'boolean', description: 'the decision records instead of the status' },
          full: { type: 'boolean', description: 'the whole status with every story, finding and claim' },
        },
      },
    })
    // the timers first, the first reading in the background: the session's start waits for neither
    $.clock.every(STATUS_MS, () => void refresh($))
    $.clock.every(LIVE_MS, () => {
      void (async () => {
        const now = await read($, cockpit)
        if (isRunning() || (now && now.status.running.length > 0)) await refresh($, false, true)
      })()
    })
    void refresh($, true)
    return next(e)
  })

  on('command.run', { command: 'factory-cockpit' }, async ($, e) => {
    if (e.args.trim() === 'close') {
      await $.ui.close({ id: PANE })
      return { text: 'Factory cockpit closed — /factory-cockpit opens it again.' }
    }
    // where it stands, printed into the transcript: the text the model reads, the row drawn from what was read then —
    // the cockpit's last reading (at most one poll old) at once, since a fresh `status --live` takes seconds; a fresh
    // one follows behind for the pane and the band
    if (e.args.trim() === 'status') {
      if (await read($, cockpit)) void refresh($, true)
      else await refresh($, true)
      const now = await read($, cockpit)
      if (!now) return { text: 'No factory in this project (.agents/factory/factory.sh is missing) — /factory-setup installs it.' }
      const at = new Date(now.updatedAt).toISOString()
      const { project, running, waiting, next, queue, delivered, total, tokens, signals } = now.status
      await update($, glances, all => ({ ...all, [at]: { at, project, running, waiting, next, queue, delivered, total, tokens, signals } }))
      return { text: glanceText(now.status, at) }
    }
    // with a cockpit read before, the pane opens on it at once and a fresh reading follows; without one, the
    // first reading decides whether there is a factory at all
    if (await read($, cockpit)) void refresh($, true)
    else await refresh($, true)
    if (!(await read($, cockpit))) {
      return { text: 'No factory in this project (.agents/factory/factory.sh is missing) — /factory-setup installs it.' }
    }
    await update($, detail, () => null)
    await $.ui.open({ id: PANE, title: 'Factory cockpit', focus: true })
    return { text: 'Factory cockpit opened.' }
  })

  // The tool's result goes back at once; what the call wrote is read behind it. The cockpit's own tool is answered here.
  on('tool.call', async ($, e, next) => {
    // the generated tool list knows the tool only once it was registered: compared as a name
    if ((e.tool as string) === TOOL_NAME) return answerTool($, e as unknown as ToolInput)
    const ran = await next(e)
    if (touchesFactory(e)) void refresh($)
    return ran
  })

  // The model reads where the factory stands beside a prompt — only when that changed since it was last told, so an
  // unchanged factory costs nothing and the prompt cache holds. A slash command carries none.
  on('prompt.submit', async ($, e, next) => {
    const now = await read($, cockpit)
    if (!now || e.text.trimStart().startsWith('/')) return next(e)
    const note = factoryNote(now.status)
    if (note === (await read($, told))) return next(e)
    await update($, told, () => note)
    return next({ ...e, context: [...(e.context ?? []), note] })
  })

  // A slash command the cockpit sent runs as a turn of its own; when any turn ends, what it wrote is read.
  on('turn.complete', async ($, e, next) => {
    const done = await next(e)
    void refresh($)
    return done
  })

  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    const now = await read($, cockpit)
    const { Text } = $.ui.resolve(e)
    if (!now) return <Text color={C.muted}>No factory in this project.</Text>
    return draw($, e, now)
  })

  // A survey holds the band before the cockpit; without a factory, or with nothing waiting or running, it stays empty.
  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    const now = await read($, cockpit)
    if (e.props.hasSurvey || !now || (now.status.waiting.length === 0 && now.status.running.length === 0 && !isRunning())) return next(e)
    return band($, e, now)
  })

  // A status `/factory-cockpit status` printed is drawn from what was read then; any other row of the command, and a
  // status this session did not read (a resumed one), keeps the engine's text.
  on('ui.render', { component: 'CommandOutput' }, async ($, e, next) => {
    const id = e.props.command.endsWith('factory-cockpit') ? glanceId(e.props.text) : null
    const glance = id ? (await read($, glances))[id] : undefined
    return glance ? glanceView($, e, glance) : next(e)
  })
}

// ---------------------------------------------------------------- the cockpit's tool

const TOOL = 'factory_status'
const TOOL_NAME = `mcp__dca-factory-cockpit__${TOOL}`
type ToolInput = { story?: unknown; epic?: unknown; decisions?: unknown; full?: unknown }

// factory.sh's own JSON, the status cut to what a question about the factory needs unless the whole is asked for.
async function answerTool($: EngineInterface, input: ToolInput) {
  const root = await $.session.root()
  if (!(await $.fs.exists(`${root}/${RUNNER}`))) return { deny: 'No factory in this project (.agents/factory/factory.sh is missing).' }
  const args =
    typeof input.story === 'string' && input.story
      ? ['status', '--story', input.story, '--format', 'json', '--live']
      : typeof input.epic === 'string' && input.epic
        ? ['status', '--epic', input.epic, '--format', 'json']
        : input.decisions === true
          ? ['decisions', '--format', 'json']
          : ['status', '--format', 'json', '--live']
  const value = await factoryJson<FactoryStatus>($, root, args)
  if (!value) return { deny: `factory.sh ${args.join(' ')} printed no JSON.` }
  const isStatus = args.length === 4 && args[0] === 'status'
  const shown =
    isStatus && input.full !== true
      ? {
          project: value.project,
          delivered: value.delivered,
          total: value.total,
          tokens: value.tokens,
          running: value.running,
          waiting: value.waiting,
          next: value.next,
          queue: value.queue,
          epics: value.epics.map(epic => ({ epic: epic.epic, title: epic.title, delivered: epic.delivered, total: epic.total, signals: epic.signals?.line })),
          signals: value.signals,
          journeys: value.journeys,
          findings: value.findings?.length ?? 0,
          claims: value.claims?.length ?? 0,
        }
      : value
  return { result: JSON.stringify(shown, null, 1) }
}

// ---------------------------------------------------------------- drawing


// The surface's elements and the cockpit's blocks over them, in the palette of Claude Code's theme — the pane and the
// band and a printed status draw from the same.
async function kit($: EngineInterface, e: RenderInput<'Pane'> | RenderInput<'AbovePrompt'> | RenderInput<'CommandOutput'>) {
  const { Box, Text, Button, ...rest } = $.ui.resolve(e)
  // the site's paper for a light theme, its deep plates for a dark one — before anything is drawn
  const theme = (await $.config.list().catch(() => [])).find(row => row.key === 'theme')
  applyPalette(/light/i.test(String(theme?.value ?? '')))
  const ui = components({
    Box,
    Text,
    Button,
    Input: 'Input' in rest ? rest.Input : null,
    Svg: 'Svg' in rest ? rest.Svg : null,
    Markdown: 'Markdown' in rest ? rest.Markdown : null,
    Code: 'Code' in rest ? rest.Code : null,
    // a pane and the band say the cells their body has; a transcript row takes the viewport's
    width: ('bodyColumns' in e.props ? e.props.bodyColumns : undefined) ?? e.viewport?.columns ?? 100,
    isGrid: e.surface === 'terminal',
  })
  return { Box, Text, ui }
}

// What waits for the person, with its answer and the way to its story, and what runs, with the way to its output — one
// item each, in the factory's order. `isLive`: the worker started here can be stopped from it (the band, not a status
// printed into the transcript).
function factoryItems($: EngineInterface, ui: Awaited<ReturnType<typeof kit>>['ui'], prefix: string, status: Pick<FactoryStatus, 'waiting' | 'running'>, isLive: boolean): RenderElement[] {
  return [
    ...status.waiting.map((wait, index) => {
      const press = waitPress(wait.story, wait.action)
      return ui.item(`${prefix}-wait-${wait.story}`, MARK_GLYPH[wait.mark] ?? '?', MARK_COLOR[wait.mark] ?? C.wait, `${wait.story} — ${press ? wait.what : `${wait.what} — ${wait.action.text}`}`, [
        press && ui.offer(`${prefix}-answer-${wait.story}`, wait.action, () => send($, press.command), { isPrimary: true, byClaude: true, hotkey: isLive && index === 0 ? 'a' : undefined }, press.label),
        ui.link(`${prefix}-story-${wait.story}`, 'open', () => void showPane($, () => openStory($, wait.story))),
      ])
    }),
    ...status.running.map((running, index) =>
      ui.item(
        `${prefix}-run-${running.story}`,
        MARK_GLYPH.running ?? '▶',
        running.interrupted ? C.fail : C.accent,
        [`${running.story} · ${running.part ? `${running.stage} · ${running.part}` : running.stage}`, running.interrupted ? 'interrupted' : running.ago, running.activity].filter(Boolean).join(' — '),
        [
          ui.link(`${prefix}-output-${running.story}`, 'output', () => void showPane($, () => showTab($, 'run'))),
          isLive && index === 0 && isRunning() && ui.button(`${prefix}-stop`, '■ stop', () => void stopWorker($), { hotkey: 'x' }),
        ],
      ),
    ),
  ]
}

// A status `/factory-cockpit status` printed into the transcript, drawn as it stood when it was read: the head with
// what is delivered, what waits and what runs as items, what comes next and what is ready.
async function glanceView($: EngineInterface, e: RenderInput<'CommandOutput'>, glance: Glance) {
  const { Box, Text, ui } = await kit($, e)
  const ready = glance.queue?.ready ?? []
  const items = factoryItems($, ui, `glance-${glance.at}`, glance, false)
  return (
    // a border's glyphs take the colour of the box around it: the frame stands on the page's colour, not the terminal's
    <Box backgroundColor={C.bg}>
      <Box flexDirection="column" flexGrow={1} borderStyle="round" borderColor={C.line} paddingX={1} backgroundColor={C.bg}>
        <Box gap={1}>
          {ui.brandMark()}
          <Text bold color={C.accent}>
            FACTORY
          </Text>
          <Text bold color={C.bright}>
            {glance.project}
          </Text>
          <Box flexGrow={1} flexShrink={1}>
            <Text color={C.muted} wrap="truncate">
              {`${glance.delivered} of ${glance.total} delivered${glance.tokens > 0 ? ` · ${fmt.tokens(glance.tokens)} tokens` : ''} · read ${moment(glance.at)}`}
            </Text>
          </Box>
          {ui.button(`glance-${glance.at}-cockpit`, 'cockpit', () => void showPane($, () => update($, detail, () => null)))}
        </Box>
        {items.length > 0 ? items : <Text color={C.done}>Nothing runs, nothing waits for you.</Text>}
        <Box gap={1}>
          <Text bold color={C.accent}>
            Next ›
          </Text>
          <Text color={C.text}>{glance.next.text}</Text>
        </Box>
        {ready.length > 0 && <Text color={C.muted}>{`ready: ${ready.slice(0, 5).join(' · ')}${ready.length > 5 ? ` · ${ready.length - 5} more` : ''}`}</Text>}
        {glance.signals?.line ? <Text color={C.muted}>{`signals: ${glance.signals.line}`}</Text> : null}
      </Box>
    </Box>
  )
}

// The band above the prompt: what waits for the person, with its answer, and what runs, with the way into the pane —
// one row each, as many as the band holds. It is quiet while nothing waits or runs: what to show is the factory's
// (`waiting`, `running`), never the band's own choice.
async function band($: EngineInterface, e: RenderInput<'AbovePrompt'>, now: Cockpit) {
  const { Box, Text, ui } = await kit($, e)
  const status = now.status
  const job = await read($, worker)
  const isWorker = isRunning() && status.running.length === 0
  const total = status.waiting.length + status.running.length + (isWorker ? 1 : 0)
  // the frame and the head take three rows; the rest is the rows', one at least
  const room = Math.max(1, (e.props.maxRows ?? 8) - 3)
  const rows = [
    ...factoryItems($, ui, 'band', status, true),
    ...(isWorker
      ? [ui.item('band-worker', MARK_GLYPH.running ?? '▶', C.accent, `worker · ${job.label}`, [ui.button('band-stop', '■ stop', () => void stopWorker($), { hotkey: 'x' })])]
      : []),
  ]
  const shown = rows.slice(0, room)
  const counts = [
    status.waiting.length > 0 && `${status.waiting.length} wait${status.waiting.length === 1 ? 's' : ''} for you`,
    status.running.length + (isWorker ? 1 : 0) > 0 && `${status.running.length + (isWorker ? 1 : 0)} running`,
    shown.length < total && `${total - shown.length} more in the cockpit`,
  ].filter(Boolean)

  return (
    // a border's glyphs take the colour of the box around it: the frame stands on the page's colour, not the terminal's
    <Box backgroundColor={C.bg} width={e.props.bodyColumns}>
      <Box flexDirection="column" flexGrow={1} borderStyle="round" borderColor={status.waiting.length > 0 ? C.wait : C.accent} paddingX={1} backgroundColor={C.bg}>
        <Box gap={1}>
          {ui.brandMark()}
          <Text bold color={C.accent}>
            FACTORY
          </Text>
          <Box flexGrow={1} flexShrink={1}>
            <Text color={C.muted} wrap="truncate">
              {counts.join(' · ')}
            </Text>
          </Box>
          {ui.button('band-cockpit', 'cockpit', () => void showPane($, () => update($, detail, () => null)), { hotkey: 'o' })}
        </Box>
        {shown}
      </Box>
    </Box>
  )
}

async function draw($: EngineInterface, e: RenderInput<'Pane'>, now: Cockpit) {
  const { Box, Text, ui } = await kit($, e)
  const at = await $.clock.now()
  const current = await read($, tab)
  const open = await read($, detail)
  const job = await read($, worker)
  const rows = e.viewport?.rows ?? 40
  const status = now.status
  const isFocused = Boolean(e.props.isFocused)
  // a view of the inflow or the cycle as a phase: its key, what waits or runs there
  const tabPhase = (one: (typeof CYCLE)[number]): Phase => ({
    key: `tab-${one.id}`,
    label: one.label,
    hotkey: one.key,
    isOpen: one.id === current && !open,
    mark:
      one.id === 'decide' && waitingCount(status) > 0
        ? { text: String(waitingCount(status)), color: C.wait }
        : one.id === 'run' && (isRunning() || status.running.length > 0)
          ? { text: '▶', color: C.accent }
          : one.id === 'delivered' && status.delivered > 0
            ? { text: String(status.delivered), color: C.done }
            : undefined,
    onPress: () => void showTab($, one.id),
  })

  // The links every view shares — one way to open a story, a record, a file.
  const storyCell = (row: Row): Cell => ({ node: ui.marked(row.mark, `story-${row.story}`, row.story, () => void openStory($, row.story)) })
  const recordCell = (record: DecisionRecord, back: Detail | null): Cell => ({
    node: ui.link(`record-${record.id}`, record.id, () => void openRecord($, now.root, record, back)),
  })
  // An unguarded epic's own act, beside its hint — the epic's name opens the epic, this writes its journey.
  const guardCell = (hint: FactoryStatus['journeys'][number]): Cell =>
    ui.offerCell(`guard-${hint.epic}`, hint.action, () => press($, hint.action), { byClaude: true }, hint.action.label || 'add guard')
  // An open record's answers as the factory offers them (`actions`): one press per option, the recommended one first in
  // weight, and a field for the person's own words; an acceptance is accepted or corrected. Each press hands its
  // command to /factory-decisions, which writes the answer into the record — the view composes none and writes nothing.
  const choices = (record: DecisionRecord): RenderElement[] => {
    const actions = (record.actions ?? []).filter(action => !action.waits_on)
    const typed = actions.filter(action => action.request?.open === 'words')
    const pressed = actions.filter(action => action.request?.open !== 'words')
    // where the person picks one of the factory's choices (a correction's reason code), the field says which come first
    const own = typed.map(action => {
      const choices = action.request?.choices ?? []
      const placeholder = choices.length > 0 ? `${action.text} — <${choices.join('|')}>: your words` : action.text
      const key = `${record.kind === 'acceptance' ? 'correct' : 'own'}-${record.id}`
      return action.queued ? ui.offer(key, action, () => {}) : ask(key, action.label ?? '', placeholder, action.skill)
    }).filter((field): field is RenderElement => Boolean(field))
    if (record.kind === 'acceptance') {
      return [
        ui.section('Your answer'),
        ui.actions(pressed.map(action => ui.offer(`accept-${record.id}`, action, () => press($, action), { isPrimary: action.primary, byClaude: true }))),
        ...own,
      ]
    }
    const recommended = pressed.find(action => action.primary)?.label
    return [
      ui.section('Your answer', recommended ? `the stage recommends ${recommended}` : 'choose an option or answer in your words'),
      ...(pressed.length > 0
        ? [
            ui.table(
              [COL.act, { name: 'option', width: 40, isWide: true }],
              pressed.map(action => [
                ui.offerCell(`option-${record.id}-${action.label}`, action, () => press($, action), { isPrimary: action.primary, byClaude: true },
                  action.primary ? `${action.label} · recommended` : action.label ?? ''),
                { text: action.text, color: C.muted },
              ]),
            ),
          ]
        : []),
      ...own,
    ]
  }
  // What the spec will say: per criterion the change, where it stands before and after, the new line or the reason.
  const specRows = async (record: DecisionRecord): Promise<RenderElement[]> => {
    const delta = await read($, specDelta)
    if (!delta || delta.story !== record.story) return []
    const changed = delta.rows.filter(row => row.verb !== 'holds')
    const where = (feature: string | null) => (feature === null ? '—' : feature || 'the context')
    return [
      ui.section('What the spec will say', `${delta.context}${delta.feature ? ` · ${delta.feature}` : ''}${delta.features.length ? ` · new feature ${delta.features.join(', ')}` : ''} · ${delta.rows.length - changed.length} hold as they are`),
      ui.table(
        [{ name: 'change', width: 8 }, { name: 'criterion', width: 30 }, { name: 'where', width: 22 }, { name: 'now', width: 30, isWide: true }],
        changed.map(row => [
          { text: row.verb, color: row.verb === 'removes' ? C.fail : row.verb === 'adds' ? C.done : C.wait, bold: true },
          { text: row.key },
          { text: row.before_feature === row.after_feature ? where(row.after_feature) : `${where(row.before_feature)} → ${where(row.after_feature)}`, color: C.muted },
          { text: row.verb === 'removes' ? row.reason || 'removed' : row.after.join(' '), color: C.muted },
        ]),
        'Nothing the spec holds changes.',
      ),
    ]
  }
  const ask = (key: string, label: string, placeholder: string, command: string) =>
    ui.ask(key, label, placeholder, value => send($, `${command} ${value}`.trim()), () => void $.prompt.fill({ text: `${command} ` }))
  const idWidth = Math.max(8, ...status.rows.map(row => row.story.length)) + 4
  const RECORD_COLUMNS = [COL.mark, { name: 'state', width: 9 }, COL.record, COL.asked, COL.what]
  const recordRow = (record: DecisionRecord, back: Detail | null = null): Cell[] => [
    ui.mark(record.kind === 'acceptance' ? 'acceptance' : 'question'),
    { text: record.state, color: record.state === 'open' ? C.wait : C.muted },
    recordCell(record, back),
    { text: fmt.when(record.asked), color: C.muted },
    { text: record.text, color: C.muted },
  ]
  const recordTable = (list: DecisionRecord[], back: Detail | null) => ui.table(RECORD_COLUMNS, list.map(record => recordRow(record, back)), 'No record.')
  // The judge's confirmed minors: a story's findings stand together, the story named once — its name opens the file.
  const FINDING_COLUMNS = [COL.mark, COL.story(idWidth), { name: 'finding', width: 30, isWide: true, weight: 3 }, { name: 'seen by · in detail → fix', width: 30, isWide: true, weight: 2 }, { name: 'where', width: 16 }, COL.act]
  const findingRow = (finding: FactoryStatus['findings'][number], index: number, list: FactoryStatus['findings']): Cell[] => [
    ui.mark('finding'),
    index > 0 && list[index - 1]?.story === finding.story
      ? {}
      : ui.open(`finding-file-${index}`, finding.story, () => void openFile($, `${now.root}/${finding.file}`, `${finding.story} / findings`, null)),
    // the sentence a person understands at once leads (dca-factory 0.84.0); a row without it shows the defect there
    { text: finding.plain || finding.defect, color: C.bright },
    // who saw it, the reviewer's own account where the sentence stands in front, and the fix
    {
      text: [[finding.perspective, finding.plain ? finding.defect : ''].filter(Boolean).join(' · '), finding.fix && finding.fix !== '—' ? `→ ${finding.fix}` : '']
        .filter(Boolean)
        .join(' '),
      color: C.muted,
    },
    // the file's name and line; the path stands in the findings file the story's name opens
    { text: finding.where.split('/').pop() ?? finding.where, color: C.muted },
    ui.offerCell(`finding-story-${index}`, finding.action, () => press($, finding.action), { byClaude: true }, 'to backlog'),
  ]

  const head = (
    <Box flexDirection="column">
      <Box borderStyle="round" borderColor={C.accent} paddingX={1}>
        <Box flexDirection="column" flexGrow={1}>
          <Box justifyContent="space-between">
            <Box gap={2}>
              {/* side by side, not nested: a Text inside a Text takes the outer colour */}
              <Box gap={1} alignItems="center">
                {ui.brandMark()}
                <Box>
                  <Text bold color={C.bright}>
                    domaincentric
                  </Text>
                  <Text bold color={C.accent}>
                    .dev
                  </Text>
                </Box>
              </Box>
              <Text color={C.line}>│</Text>
              <Text bold color={C.accent}>
                FACTORY COCKPIT
              </Text>
            </Box>
            {ui.button('close', '✕ close', () => void $.ui.close({ id: PANE }), { hotkey: 'q' })}
          </Box>
          <Box gap={2} marginTop={1}>
            <Text bold color={C.accent}>
              PROJECT
            </Text>
            <Text bold color={C.bright}>
              {now.project}
            </Text>
            <Text color={C.muted}>
              {status.delivered} of {status.total} stories delivered
              {status.tokens > 0 ? ` · ${fmt.tokens(status.tokens)} tokens` : ''}
              {job.state === 'running' ? ' · worker ▶' : ''}
            </Text>
          </Box>
        </Box>
      </Box>
      <Box marginTop={1}>
        {ui.phases(
          [
            { key: 'tab-describe', label: 'Describe', hotkey: '0', isOpen: current === 'describe' && !open, onPress: () => void showTab($, 'describe') },
            { key: 'setup', label: '✦ setup', isOpen: false, onPress: () => send($, '/factory-setup') },
            { key: 'update', label: '✦ update', isOpen: false, onPress: () => send($, '/factory-update') },
          ],
          INFLOW.map(tabPhase),
          CYCLE.map(tabPhase),
          [{ key: 'tab-rules', label: 'Rules', hotkey: '6', isOpen: current === 'rules' && !open, onPress: () => void showTab($, 'rules') }],
        )}
      </Box>
      {status.waiting.length > 0 && ui.banner(C.wait, status.waiting.map(wait => `${MARK_GLYPH[wait.mark] ?? '?'} ${wait.story} — ${wait.what}`))}
      <Box gap={1} marginTop={1}>
        <Text bold color={C.accent}>
          Next ›
        </Text>
        <Text color={C.text}>{status.next.text}</Text>
      </Box>
      {now.isBehind && (
        <Box gap={1}>
          <Text color={C.wait}>This project's pipeline is older than the cockpit reads — the description and discovery views stay empty.</Text>
          {ui.link('behind-update', '✦ update', () => send($, '/factory-update'))}
        </Box>
      )}
    </Box>
  )

  const page = (body: RenderElement | RenderElement[], hint: string) => (
    // the painted surface fills the pane: at least the rows the surface gave its body, the whole width
    <Box flexDirection="column" paddingX={1} paddingY={1} backgroundColor={C.bg} minHeight={e.props.scroll?.bodyRows ?? rows} width={e.props.bodyColumns ?? '100%'}>
      {head}
      {/* the body takes what the page leaves, so the keys stand at the pane's foot */}
      <Box flexDirection="column" marginTop={1} flexGrow={1}>
        {body}
      </Box>
      {ui.keys(isFocused, hint)}
    </Box>
  )

  // ---- one process's output: what it read, edited and ran, a shared one's stages as headings
  if (open?.kind === 'output') {
    const lines = await read($, outputLines)
    return page(
      [
        <Box gap={1}>
          <Text bold color={C.bright}>
            {open.story} / {open.process}
          </Text>
        </Box>,
        ui.actions([
          ui.button('back', '← back', () => void (open.back?.kind === 'story' ? openStory($, open.back.id, open.back.pane) : update($, detail, () => open.back)), { hotkey: 'b' }),
        ]),
        ui.framed(ui.log(lines.slice(-Math.max(10, rows - 12)), 'This process wrote nothing.')),
      ],
      'b back',
    )
  }

  // ---- a file: a description, a discovery report, a hand-over, a decision record
  if (open?.kind === 'file') {
    const text = await read($, fileText)
    const record = now.decisions.find(one => `${now.root}/${one.path}` === open.path && (one.state === 'open' || one.state === 'draft'))
    return page(
      [
        <Box gap={1}>
          <Text bold color={C.bright}>
            {open.title}
          </Text>
        </Box>,
        ui.actions([
          ui.button('back', '← back', () => void (open.back?.kind === 'story' ? openStory($, open.back.id, open.back.pane) : update($, detail, () => open.back)), { hotkey: 'b' }),
          ui.button('edit', '✎ edit', () => void editFile($, open.path), { hotkey: 'e' }),
        ]),
        ...(record?.kind === 'acceptance' ? await specRows(record) : []),
        ...(record ? choices(record) : []),
        ui.framed(ui.file(text, open.path) ?? ui.doc(text)),
      ],
      record ? 'b back · e edit in your editor · an answer goes to /factory-decisions' : 'b back · e edit in your editor',
    )
  }

  // ---- one story: its pipeline, numbers, passes, history, hand-overs and decisions
  if (open?.kind === 'story') {
    const row = status.rows.find(one => one.story === open.id)
    const events = now.journals[open.id] ?? []
    const stored = await read($, storyView)
    const view = stored?.story === open.id ? stored : null
    // a reviewer only for a perspective the profile asks for now — never one an earlier profile named
    const shownProcess = (name: string) => isShownProcess(name, status.perspectives)
    const perStage = view ? Object.entries(view.stages).filter(([name]) => shownProcess(name)) : []
    const longest = Math.max(1, ...perStage.map(([, one]) => one.seconds))
    const denials = perStage.flatMap(([name, one]) =>
      (one.denials ?? []).map(d => ({ where: d.stage && d.stage !== name ? `${name} · ${d.stage}` : name, tool: d.tool, command: d.command })),
    )
    const records = now.decisions.filter(record => record.story === open.id)
    const waitAt = status.waiting.find(wait => wait.story === open.id)
    const press = waitAt ? waitPress(waitAt.story, waitAt.action) : null
    const waits = press !== null
    const shown = events.filter(event => isHistory(event) && shownProcess(event.stage)).slice(-Math.max(4, rows - 34))
    const mark = row?.mark ?? 'none'
    // which view opens: the person's press, else the factory's choice, else — an older pipeline — the pipeline while
    // it runs or waits for the person
    const pane = open.pane ?? view?.view ?? (mark === 'running' || waits ? 'pipeline' : 'story')
    const showPane = (next: 'story' | 'pipeline') => void update($, detail, () => ({ kind: 'story', id: open.id, pane: next }) as Detail)
    const criteria = view?.scenarios
      ? [ui.section('Criteria', `${view.scenarios.length} scenario${view.scenarios.length === 1 ? '' : 's'}`), ui.scenarios(view.scenarios)]
      : []
    // what the story is and what it must do, in its own words — the factory's sections in its order, the criteria
    // where they stand; a pipeline older than the sections gives its words and criteria alone
    const storyPart = view?.sections
      ? ui.sections(view.sections, view.criteria_at, criteria)
      : [...(view?.description ? [ui.section('Story'), ui.prose(view.description)] : []), ...criteria]
    const storyHead = [
      <Box gap={1}>
        <Text bold color={MARK_COLOR[mark]}>
          {MARK_GLYPH[mark]}
        </Text>
        <Text bold color={C.bright}>
          {open.id} — {row?.title ?? ''}
        </Text>
      </Box>,
      ...(view?.situation ? [ui.situation(view.situation, MARK_COLOR[mark])] : []),
      ui.fields(
        [
          { label: 'state', text: row?.state ?? '', color: MARK_COLOR[mark], bold: true },
          { label: 'epic', text: row?.epic ?? '' },
          view?.context && { label: 'context', text: view.context },
        ],
        2,
      ),
    ]
    // how the pipeline took it: the factory's numbers, passes, history, hand-overs, outputs and decisions
    const pipelinePart = () => [
        ui.fields(
          [
            view && view.criteria > 0 && !view.scenarios && { label: 'criteria', text: `${view.criteria} acceptance criteria` },
            row?.started && { label: 'started', text: moment(row.started) },
            row?.delivered && { label: 'delivered', text: moment(row.delivered), color: C.done },
            view?.accepted_by && { label: 'accepted', text: view.accepted_by, color: C.done },
            row && row.seconds > 0 && { label: 'worked', text: fmt.time(row.seconds) },
            row && row.tokens > 0 && { label: 'tokens', text: fmt.tokens(row.tokens) },
            row && row.cost > 0 && { label: 'cost', text: fmt.cost(row.cost) },
            row?.flaky && row.flaky.length > 0 && { label: 'flaky', text: `${row.flaky.join(' · ')} — red in a whole suite, green alone; no round`, color: C.wait },
          ],
          2,
        ),
        // what the gates recorded about the story (dca-factory 0.89.0) — absent from an older pipeline
        ...(view?.signals ? [ui.section('Signals', 'what the gates recorded'), ui.fields(signalFields(view.signals), 2)] : []),
        ui.section('Pipeline'),
        ui.chips(stagesOf(events).filter(run => shownProcess(run.stage)), at),
        ui.section('Time per stage', "the factory's own numbers"),
        ui.table(
          [COL.stage, { name: 'share', width: 20, isElastic: true }, COL.time, COL.runs, COL.tokens, COL.cost, { name: 'denied', width: 6, isNumber: true }, { name: 'model', width: 18 }],
          perStage.flatMap(([name, one]) => [
            [
              { text: name, bold: true },
              { node: ui.progress(one.seconds, longest, 20, C.accent, true) },
              { text: fmt.time(one.seconds) },
              { text: String(one.runs), color: one.runs > 1 ? C.wait : C.muted },
              { text: fmt.tokens(one.tokens) },
              { text: fmt.cost(one.cost) },
              { text: one.denied ? String(one.denied) : '', color: C.wait },
              { text: one.models.join(', ') || '—', color: C.muted },
            ],
            // the stages inside a shared builder or verifier: time and tokens from its stream, the cost an estimate
            ...(one.parts ?? []).map(part => [
              { text: `  · ${part.stage}`, color: C.muted },
              { node: ui.progress(part.seconds, longest, 20, C.line, true) },
              { text: fmt.time(part.seconds), color: C.muted },
              { text: '' },
              { text: fmt.tokens(part.tokens), color: C.muted },
              { text: part.cost === null ? '—' : `≈${fmt.cost(part.cost)}`, color: C.muted },
              { text: part.denied ? String(part.denied) : '', color: C.wait },
              { text: '' },
            ]),
            // parts an older reading froze before their stream was cleared (dca-factory 0.90.1): said, not shown as whole
            ...(one.parts_incomplete
              ? [[{ text: '  · parts incomplete — stream cleared before 0.90.1', color: C.wait }, { text: '' }, { text: '' }, { text: '' }, { text: '' }, { text: '' }, { text: '' }, { text: '' }]]
              : []),
          ]),
          'Not run yet.',
        ),
        // the calls a stage was denied — a headless stage has nobody to grant one, and spends a turn on another way
        // the same stages by the four token classes the tool reports — what the sum hides
        ui.section('Tokens per stage', 'cache read ≈ a tenth of input, output five times; a part\'s output ≈'),
        ui.table(
          [COL.stage, { name: 'input', width: 8, isNumber: true }, { name: 'output', width: 9, isNumber: true }, { name: 'cache write', width: 11, isNumber: true }, { name: 'cache read', width: 10, isNumber: true }, COL.tokens],
          perStage.flatMap(([name, one]) => [
            [
              { text: name, bold: true },
              { text: fmt.tokens(one.input ?? 0) },
              { text: fmt.tokens(one.output ?? 0) },
              { text: fmt.tokens(one.cache_write ?? 0) },
              { text: fmt.tokens(one.cache_read ?? 0) },
              { text: fmt.tokens(one.tokens), bold: true },
            ],
            ...(one.parts ?? []).map(part => [
              { text: `  · ${part.stage}`, color: C.muted },
              { text: fmt.tokens(part.input ?? 0), color: C.muted },
              { text: (part.output ?? 0) > 0 ? `≈${fmt.tokens(part.output ?? 0)}` : '—', color: C.muted },
              { text: fmt.tokens(part.cache_write ?? 0), color: C.muted },
              { text: fmt.tokens(part.cache_read ?? 0), color: C.muted },
              { text: fmt.tokens(part.tokens), color: C.muted },
            ]),
          ]),
          'Not run yet.',
        ),
        ...(denials.length > 0
          ? [
              ui.section('Denied', 'calls refused without asking — each a turn spent'),
              ui.table(
                [{ name: 'stage', width: 20 }, { name: 'tool', width: 6 }, { name: 'call', width: 30, isWide: true }],
                denials.map(one => [{ text: one.where, color: C.muted }, { text: one.tool, color: C.muted }, { text: one.command, color: C.wait }]),
                '',
              ),
            ]
          : []),
        ui.section('Passes'),
        ui.table(
          [{ name: '#', width: 2, isNumber: true }, { name: 'pass', width: 16 }, COL.started, COL.time, { name: 'waited', width: 10, isNumber: true }, COL.tokens, { name: 'stages', width: 20, isWide: true }],
          (view?.passes ?? []).map((pass, index) => [
            { text: String(index + 1), color: C.muted },
            { text: pass.label, color: index === 0 ? C.done : C.wait },
            { text: fmt.when(pass.start), color: C.muted },
            { text: fmt.time(pass.seconds) },
            { text: fmt.time(pass.waited), color: C.muted },
            { text: fmt.tokens(pass.tokens) },
            { text: pass.stages.join(' '), color: C.muted },
          ]),
          'No pass yet.',
        ),
        ui.section('History', 'UTC'),
        ui.table(
          [{ name: 'day', width: 10 }, { name: 'time', width: 9 }, { name: 'event', width: 8 }, { ...COL.stage, isWide: true }],
          shown.map((event, index) => {
            const isGate = event.kind === 'gate'
            const passed = event.fields.exit === '0'
            return [
              { text: index === 0 || day(shown[index - 1]?.at ?? '') !== day(event.at) ? day(event.at) : '', color: C.muted, bold: true },
              { text: clock(event.at), color: C.muted },
              {
                text: isGate ? (passed ? 'gate ✓' : 'gate ✗') : event.kind === 'stage-start' ? '▶ start' : '■ end',
                color: isGate ? (passed ? C.done : C.fail) : event.kind === 'stage-start' ? C.accent : C.muted,
              },
              { text: isGate && gateBy(event) !== 'runner' ? `${event.stage} · by ${gateBy(event)}` : event.stage },
            ]
          }),
        ),
        ui.section('Hand-over'),
        ui.table(
          [{ name: 'file', width: 20 }],
          (now.handovers[open.id] ?? []).map(file => [
            ui.open(`file-${file}`, file, () => void openFile($, handoverPath(now.root, open.id, file), `${open.id} / ${file}`, open)),
          ]),
          'No hand-over yet.',
        ),
        ui.section('Output', 'what each process read, edited and ran'),
        ui.table(
          [{ name: 'process', width: 20 }],
          (now.outputs[open.id] ?? []).filter(shownProcess).map(process => [
            ui.open(`output-${process}`, process, () => void openOutput($, now.root, open.id, process, open)),
          ]),
          // the raw streams go some days after the delivery (dca-factory 0.89.0); the journal keeps the record
          ((pruned) => (pruned ? `Cleared ${pruned.fields.days ?? '?'} days after the delivery — the journal keeps the record.` : 'No stage has run yet.'))(
            events.findLast(event => event.kind === 'pruned'),
          ),
        ),
        ui.section('Decisions'),
        recordTable(records, { ...open, pane }),
      ]
    return page(
      [
        ...storyHead,
        ui.actions([
          ui.button('back', '← back', () => void update($, detail, () => null), { hotkey: 'b' }),
          row && !row.done && !isRunning() && ui.button('run', '▶ Run (worker)', () => void runWorker($, `run ${open.id}`, ['run', '--story', open.id]), { hotkey: 'r', isPrimary: true }),
          row && !row.done && ui.button('session', 'run in this session', () => send($, `/factory-run ${open.id}`), { hotkey: 'e', byClaude: true }),
          press && waitAt && ui.offer('answer', waitAt.action, () => send($, press.command), { hotkey: 'a', isPrimary: true, byClaude: true }, press.label),
          row?.done && ui.button('verify', 'verify', () => send($, `/factory-verify ${open.id}`), { hotkey: 'v', byClaude: true }),
          view?.path ? ui.button('open-story', 'open story.md', () => void openFile($, `${now.root}/${view.path}`, `${open.id} / story.md`, { ...open, pane }), { hotkey: 'o' }) : null,
        ]),
        ui.views([
          { key: 'view-story', label: 'Story', hotkey: 's', isOpen: pane === 'story', onPress: () => showPane('story') },
          { key: 'view-pipeline', label: 'Pipeline', hotkey: 'p', isOpen: pane === 'pipeline', onPress: () => showPane('pipeline') },
        ]),
        ...(pane === 'story' ? storyPart : pipelinePart()),
      ],
      `b back · s story · p pipeline${row && !row.done ? ' · r run · e in session' : ''}${waits ? ' · a answer' : ''}${view?.path ? ' · o open story.md' : ''}`,
    )
  }

  // ---- the foundation and the five steps of the cycle
  const story = (row: Row): Cell[] => [
    storyCell(row),
    { text: row.state, color: MARK_COLOR[row.mark] },
    { text: row.stage, color: C.muted },
    { text: row.passes > 0 ? String(row.passes) : '—', color: row.passes > 1 ? C.wait : C.muted },
    { text: fmt.when(row.started), color: C.muted },
    { text: fmt.time(row.seconds) },
    { text: fmt.tokens(row.tokens) },
    { text: fmt.cost(row.cost) },
  ]
  const storyColumns = [COL.story(idWidth), COL.state, COL.stage, COL.passes, COL.started, COL.worked, COL.tokens, COL.cost]

  // the domain as designed and what holds in each context (`factory.sh spec`) — part of the description
  const domainPart = async (): Promise<RenderElement[]> => {
    const holds = await read($, specView)
    if (!holds) return []
    const open = (c: SpecContext) => c.features.reduce((n, f) => n + f.rules.reduce((m, r) => m + r.criteria.filter(x => x.changed_by.length > 0).length, 0), 0) + c.coming.length
    return [
      ui.section('Domain', 'the contexts as designed, and what holds in each — Enter opens a context'),
      ui.table(
        [{ name: 'context', width: 14 }, { name: 'subdomain', width: 12 }, { name: 'features', width: 8, isNumber: true }, { name: 'criteria', width: 8, isNumber: true }, { name: 'open', width: 6, isNumber: true }, { name: 'health', width: 18 }, { name: 'what it is for', width: 30, isWide: true }],
        holds.contexts.map((c): Cell[] => [
          ui.open(`ctx-${c.context}`, c.context, () => void update($, detail, () => ({ kind: 'spec-context', context: c.context, back: null }) as Detail)),
          { text: c.subdomain, color: C.muted },
          { text: String(c.features.length) },
          { text: String(c.criteria) },
          { text: open(c) ? String(open(c)) : '—', color: open(c) ? C.wait : C.muted },
          { text: !c.health ? '' : c.health.orphaned || c.health.untested ? `${c.health.orphaned} gone · ${c.health.untested} untested` : 'all tested', color: c.health && (c.health.orphaned || c.health.untested) ? C.fail : C.muted },
          { text: c.purpose, color: C.muted },
        ]),
        'No context yet.',
      ),
    ]
  }
  if (current === 'describe' && !open) {
    return page(
      [
        ui.section('Project description', 'the foundation — written once, changed when the product or the technical situation moves'),
        ui.table(
          [COL.mark, { name: 'file', width: 12 }, { name: 'sections', width: 30, isWide: true }, { name: 'open', width: 20, isWide: true }, COL.act],
          (status.description ?? []).map(part => {
            const path = `${now.root}/${part.path}`
            const name = part.path.split('/').pop() ?? part.part
            const gaps = [...part.missing.map(h => `missing ${h}`), ...part.empty.map(h => `empty ${h}`)]
            return [
              ui.mark(!part.present ? 'missing' : gaps.length > 0 ? 'look' : 'done'),
              part.present ? ui.open(`doc-${part.part}`, name, () => void openFile($, path, name, null)) : { text: name, color: C.fail },
              { text: part.present ? part.sections.join(' · ') : 'missing — Describe writes it', color: C.muted },
              { text: gaps.join(' · ') || '—', color: gaps.length > 0 ? C.wait : C.muted },
              part.present ? ui.open(`edit-${part.part}`, '✎ edit', () => void editFile($, path)) : {},
            ]
          }),
          'No description view — update the pipeline.',
        ),
        ...(await domainPart()),
        ask('change', 'Change the description', 'what should change? e.g. "the shop also sells gift cards"', '/dca-describe'),
        ui.actions([ui.button('describe', 'describe / complete the project', () => send($, '/dca-describe'), { isPrimary: true, byClaude: true })]),
      ],
      'Enter on a file opens it · ✎ edit opens it in your editor · type a change, Enter sends it',
    )
  }

  // One topic and one epic as they are drawn in their own detail view, opened from the tab's overview.
  type Epic = (typeof status.epics)[number]
  const topicBody = (topic: Topic) => (
    <Box flexDirection="column">
      {ui.card(
        {
          title: topic.title,
          meta: `${topic.proposals.length} proposed epic${topic.proposals.length === 1 ? '' : 's'} · ${topic.proposals.filter(p => p.epic).length} in the backlog`,
        },
        [ui.button(`report-${topic.topic}`, 'open report', () => void openFile($, `${now.root}/${topic.report}`, topic.title, open), { isPrimary: true })],
        [
          { label: 'topic', text: topic.topic },
          { label: 'report', text: topic.report, color: C.muted },
          topic.description_changes.length > 0 && { label: 'changes', text: `${topic.description_changes.length} to the description`, color: C.wait },
        ],
      )}
      {ui.table(
        [COL.mark, { name: 'proposal', width: 18 }, COL.outcome, { name: 'goal', width: 24, isWide: true }, COL.act],
        topic.proposals.map(proposal => [
          ui.mark(proposal.epic ? 'done' : 'proposed'),
          { text: proposal.id, bold: true },
          outcomeCell(proposal.metric),
          { text: proposal.goal, color: C.muted },
          proposal.epic
            ? ui.open(`epic-of-${proposal.id}`, `epic ${proposal.epic}`, () => void showDetail($, { kind: 'epic', epic: proposal.epic, back: open }))
            : (proposal.actions ?? []).map(action => ui.offerCell(`release-${topic.topic}-${proposal.id}`, action, () => press($, action), { isPrimary: action.primary, byClaude: true }))[0] ?? { text: '' },
        ]),
        'No proposed work in the report yet.',
      )}
      {topic.description_changes.length > 0 &&
        ui.table(
          [{ name: 'description', width: 24 }, { name: 'change', width: 30, isWide: true }, COL.act],
          topic.description_changes.map((change, index) => [
            { text: change.target, color: C.wait },
            { text: change.change, color: C.muted },
            (change.actions ?? []).map(action => ui.offerCell(`describe-${topic.topic}-${index}`, action, () => press($, action), { byClaude: true }))[0] ?? { text: '' },
          ]),
        )}
    </Box>
  )
  // One epic on one page: what it is for — intent, goal, outcome, domain contact — then the sections of its file the
  // head does not say, then its stories newest first, in the order and where the factory puts them. The factory's
  // epic view where the pipeline has one; the status's fields else.
  const epicBody = (epic: Epic, view: EpicView | null) => {
    const cells = epicCells(epic)
    const path = view?.path || epic.path
    const stories = [
      ui.section('Stories', 'newest first'),
      ui.table(storyColumns, epic.rows.map(story), 'no stories yet — ✦ suggest stories: Claude drafts the first, you release them'),
    ]
    return (
      <Box flexDirection="column">
        {ui.card(
          {
            title: epic.title || epic.epic,
            color: cells.isDone ? C.done : undefined,
            progress: { done: epic.delivered, total: epic.total },
            meta: cells.meta,
          },
          [
            // the epic's own presses, as the factory offers them: its next stories, its drafts released, its journey
            ...(epic.actions ?? []).map(action =>
              ui.offer(`${EPIC_PRESS[action.request?.kind ?? ''] ?? action.request?.kind}-${epic.epic}`, action, () => press($, action), { isPrimary: action.primary, byClaude: true })),
            Boolean(path) && ui.button(`open-epic-${epic.epic}`, 'open epic.md', () => void openFile($, `${now.root}/${path}`, `${epic.epic} / epic.md`, open), { hotkey: 'o' }),
          ],
          [
            (view?.intent || epic.intent) && { label: 'intent', text: view?.intent || epic.intent || '' },
            epic.goal && { label: 'goal', text: epic.goal },
            epic.metric && { label: 'outcome', ...outcomeCell(epic.metric) },
            (view?.domain_contact || epic.domain_contact) && { label: 'domain', text: view?.domain_contact || epic.domain_contact || '' },
            epic.discovery && { label: 'discovery', text: epic.discovery, color: C.muted },
          ],
        )}
        {view?.situation ? ui.situation(view.situation, cells.isDone ? C.done : C.text) : null}
        {view?.sections
          ? ui.sections(view.sections, view.stories_at, stories)
          : [...(view?.description ? [ui.prose(view.description)] : []), ...stories]}
      </Box>
    )
  }
  const journeys = () =>
    status.journeys.length > 0
      ? [
          ui.section('Journeys'),
          ui.table(
            [COL.mark, COL.epic, { name: 'journey', width: 30, isWide: true }, COL.act],
            status.journeys.map(hint => [ui.mark('journey'), { text: hint.epic }, { text: hint.text, color: C.wait }, guardCell(hint)]),
          ),
        ]
      : []
  // back goes where the view came from — a topic that opened an epic — or to the tab's overview
  const back = (to: Detail | null | undefined) => ui.actions([ui.button('back', '← back', () => void update($, detail, () => to ?? null), { hotkey: 'b' })])

  // ---- one topic, one epic
  // ---- what holds: the contexts, one context's model and features, one criterion and a change of it
  const spec = await read($, specView)
  const changes = (c: SpecContext) => c.features.reduce((n, f) => n + f.rules.reduce((m, r) => m + r.criteria.filter(x => x.changed_by.length > 0).length, 0), 0) + c.coming.length
  const asked = (key: string, label: string, placeholder: string, prefix: string) =>
    ui.ask(key, label, placeholder, value => send($, `/factory-backlog ${prefix.replace(/\s+/g, ' ')} ${value}`.trim()), () => void $.prompt.fill({ text: `/factory-backlog ${prefix.replace(/\s+/g, ' ')} ` }))
  if (open?.kind === 'spec-criterion') {
    const c = spec?.contexts.find(one => one.context === open.context)
    const feature = c?.features.find(f => f.rules.some(r => r.criteria.some(x => x.key === open.key)))
    const rule = feature?.rules.find(r => r.criteria.some(x => x.key === open.key))
    const item = rule?.criteria.find(x => x.key === open.key)
    return page(
      [
        back(open.back),
        item
          ? ui.card({ title: item.key, meta: `${open.context}${feature?.feature ? ' · ' + feature.feature : ''}${rule?.rule ? ' · Rule: ' + rule.rule : ''}` }, [],
              [
                ...item.lines.filter(line => !line.startsWith('####')).map(line => ({ label: (line.match(/^\s*-\s*(Given|When|Then|And|But)\b/)?.[1] ?? 'holds').toLowerCase(), text: line.replace(/^\s*-\s*(Given|When|Then|And|But)?\s*/, '') })),
                { label: 'test', text: item.tests.join(', ') || 'no test named', color: C.muted },
                ...(item.health ? [{ label: 'proof', text: item.health.proof + (item.health.missing.length ? ` — gone: ${item.health.missing.join(', ')}` : ''), color: item.health.proof === 'tested' ? C.done : C.fail },
                  { label: 'delivered', text: item.health.delivered_by ? `${item.health.delivered_by.story} (${item.health.delivered_by.how || '—'})` : 'no delivered story brought it', color: C.muted }] : []),
                ...item.changed_by.map(ch => ({ label: ch.verdict, text: `${ch.story} — ${ch.title} (${ch.status})`, color: C.wait })),
              ])
          : <Text color={C.muted}>No such criterion.</Text>,
        ...(item?.fix ? [asked(`fix-${item.key}`, 'Fix this', 'anything to add — it becomes a draft task', item.fix.request.prefix)] : []),
        ...(item?.change ? [asked(`change-${item.key}`, 'Change this', 'what should hold instead — it becomes a draft story', item.change.request.prefix)] : []),
      ],
      'b back · type a change, Enter writes it as a draft story',
    )
  }
  if (open?.kind === 'spec-context') {
    const c = spec?.contexts.find(one => one.context === open.context)
    if (!c) return page([back(open.back), <Text color={C.muted}>No such context.</Text>], 'b back')
    return page(
      [
        back(open.back),
        ui.section(c.context, [c.subdomain, c.purpose].filter(Boolean).join(' · ')),
        ...c.model.map(group => <Text>
          <Text bold>{group.kind}: </Text><Text color={C.muted}>{group.terms.map(t => t.name).join(', ')}</Text>
        </Text>),
        ...c.features.flatMap(feature => [
          ui.section(feature.feature || 'the context itself', `${feature.rules.reduce((n, r) => n + r.criteria.length, 0)} criteria`),
          ui.table(
            [{ name: 'criterion', width: 34 }, { name: 'rule', width: 30, isWide: true }, { name: 'open', width: 22 }],
            feature.rules.flatMap(rule => rule.criteria.map((item): Cell[] => [
              ui.open(`crit-${item.key}`, item.key, () => void update($, detail, () => ({ kind: 'spec-criterion', context: c.context, key: item.key, back: open }) as Detail)),
              { text: rule.rule, color: C.muted },
              { text: item.changed_by.map(ch => `${ch.verdict} ${ch.story}`).join(', ') || '—', color: item.changed_by.length ? C.wait : C.muted },
            ])),
          ),
          ...(feature.add ? [asked(`add-${c.context}-${feature.feature}`, 'Add a scenario', 'what should hold that does not yet', feature.add.request.prefix)] : []),
        ]),
        ...(c.coming.length ? [ui.section('Coming', 'new criteria of open stories'), ...c.coming.map(s => <Text color={C.wait}>{s.story} ({s.status}): {s.keys.map(k => k.key).join(', ')}</Text>)] : []),
      ],
      'b back · Enter on a criterion opens it',
    )
  }
  if (open?.kind === 'topic') {
    const topic = now.topics.find(one => one.topic === open.topic)
    return page([back(open.back), topic ? topicBody(topic) : <Text color={C.muted}>No such topic.</Text>], 'b back · ✦ make epic: Claude writes the proposal as an epic')
  }
  if (open?.kind === 'wish') {
    const view = await read($, wishView)
    const w = view?.id === open.id ? view : null
    if (!w) return page([back(open.back ?? null), <Text color={C.muted}>Reading the wish…</Text>], 'b back')
    const records = new Map(w.records.map(record => [record.id, record] as const))
    const said = (step: WishStep) => [
      ...(step.kind === 'words' ? [{ label: 'words', text: w.words }] : []),
      ...(step.lines ?? []).map(line => ({ label: '·', text: line, color: C.muted })),
      ...(step.paraphrase ? [{ label: 'in its words', text: step.paraphrase }] : []),
      ...(step.verdict === 'differs' ? [{ label: 'differs', text: `${step.differs ?? ''}${step.became ? ` → ${step.became}` : ''}`, color: C.wait }] : []),
      ...(step.rows ?? []).map(row => ({ label: row.outcome === 'corrected' ? '✓ corrected' : '? asked you',
        text: `${row.text}${row.became ? ` → ${row.became}` : ''}${row.source ? ` · ${row.source}` : ''}`, color: row.outcome === 'corrected' ? C.done : C.wait })),
      ...(step.risk ? [{ label: step.risk.place, text: step.risk.why, color: step.risk.place === 'danger-zone' ? C.wait : C.done }] : []),
      ...(step.answers ?? []).map(answer => ({ label: '✓', text: `${answer.question} → ${answer.answer}`, color: C.done })),
    ]
    const open_ = (step: WishStep) => (step.records ?? []).map(id => records.get(id)).filter((record): record is DecisionRecord => !!record && (record.actions ?? []).length > 0)
    const release = w.actions.find(action => action.label === 'release')
    return page(
      [
        back(open.back ?? null),
        ui.card({ title: w.story?.title || w.words, meta: `wish ${w.id} · ${w.state_text}${w.by ? ` · ${w.by}` : ''}${w.figures.took ? ` · ${w.figures.took}` : ''}${w.figures.rounds ? ` · rounds ${w.figures.rounds}` : ''}` }, [], []),
        ...w.steps.flatMap(step => [
          ui.card({ title: `${STEP_MARK[step.state] ?? '·'} ${step.title}`, meta: `${STEP_WORD[step.state] ?? step.state}${step.said ? ` · ${step.said}` : ''}` }, [], said(step)),
          ...open_(step).flatMap(record => [ui.card({ title: record.text, meta: `question · ${record.id}` }, [], []), ...choices(record)]),
          ...(step.kind === 'release' && step.state === 'now' && release ? [ui.actions([ui.offer(`release-${w.id}`, release, () => press($, release), { isPrimary: true, byClaude: true })])] : []),
        ]),
      ],
      'b back · the thread is read again with each look',
    )
  }
  if (open?.kind === 'epic') {
    const epic = status.epics.find(one => one.epic === open.epic)
    const stored = await read($, epicView)
    const view = stored?.epic === open.epic ? stored : null
    return page(
      [back(open.back), epic ? epicBody(epic, view) : <Text color={C.muted}>No such epic.</Text>],
      'b back · o open epic.md · ✦ suggest stories: Claude drafts them, you release them · Enter on a story opens it',
    )
  }

  // ---- the rules: each kind's flow, a stage's rules, one rule — as `factory.sh rules` says them
  const book = await read($, rulesView)
  const byId = new Map((book?.rules ?? []).map(one => [one.id, one] as const))
  const ruleRow = (id: string, back: Detail | null): Cell[] => {
    const one = byId.get(id)
    return [
      ui.open(`rule-${id}`, id, () => void update($, detail, () => ({ kind: 'rule', id, back }) as Detail)),
      { text: one?.enforcement ?? '', color: one?.enforcement === 'gate' ? C.text : one?.enforcement === 'runner' ? C.accent : C.wait },
      { text: one?.part ?? '', color: C.muted },
      { text: one?.text || one?.when || '', color: C.muted },
    ]
  }
  const ruleColumns = [{ name: 'rule', width: 22 }, { name: 'held by', width: 10 }, { name: 'part', width: 11 }, { name: 'when', width: 40, isWide: true }]
  if (open?.kind === 'rule') {
    const one: Rule | undefined = byId.get(open.id)
    return page(
      [
        back(open.back),
        one
          ? ui.card(
              { title: one.id, meta: `${one.enforcement} · ${one.part} · ${one.stages.join(', ') || 'outside the stages'} · ${one.kinds.join(', ') || 'every kind'}` },
              [],
              [
                { label: one.text ? 'where' : 'when', text: one.when },
                !!one.text && { label: 'told', text: one.text },
                !!one.why && { label: 'why', text: one.why },
                ...one.outcomes.map(o => ({ label: o.state, text: o.said + (o.goes.length ? ` → ${o.goes.join(', ')}` : ''), color: o.state === 'fail' ? C.fail : o.state === 'pass' ? C.done : C.wait })),
                one.reports.length > 0 && { label: 'reports', text: one.reports.join(', '), color: C.muted },
                { label: 'source', text: one.source, color: C.muted },
              ],
            )
          : <Text color={C.muted}>No such rule.</Text>,
      ],
      'b back',
    )
  }
  if (open?.kind === 'rules-stage') {
    const kind = await read($, ruleKind)
    const step = book?.flow[kind]?.steps.find(one => one.stage === open.stage)
    const slots: [string, string[]][] = open.stage === 'outside' ? [['outside the stages', book?.outside ?? []]]
      : step ? [['gate before', step.gate_before], ['told', step.told], ['gate after', step.gate_after], ['a pass does', step.passed], ['the runner decides', step.decided]] : []
    return page(
      [
        back(open.back),
        ...slots.filter(([, ids]) => ids.length > 0).flatMap(([label, ids]) => [ui.section(label, `${ids.length}`), ui.table(ruleColumns, ids.map(id => ruleRow(id, open)))]),
      ],
      'b back · Enter on a rule opens it',
    )
  }
  if (current === 'rules') {
    if (!book) return page([ui.section('Rules'), <Text color={C.muted}>No rulebook — this project's pipeline is older than dca-factory 0.103.0, or factory.sh rules failed.</Text>], '')
    const kind = await read($, ruleKind)
    const flow = book.flow[kind] ?? { every_gate: [], steps: [], edges: [], svg: undefined }
    const at = new Map(flow.steps.map((one, index) => [one.stage, index] as const))
    const backFrom = (stage: string) =>
      [...new Set(flow.edges.filter(e => at.has(e.target) && e.target === stage && (at.get(e.target) ?? 0) < (at.get(e.source) ?? 0)).map(e => e.source))].join(', ')
    const count = (ids: string[]): Cell => ({ text: ids.length > 0 ? String(ids.length) : '—', color: ids.length > 0 ? C.text : C.muted })
    return page(
      [
        ui.section('Rules', `${book.rules.length} rules · what the gate checks, the runner decides and each stage is told`),
        ui.actions(Object.keys(book.flow).map(one => ui.button(`kind-${one}`, one, () => void update($, ruleKind, () => one), { isPrimary: one === kind }))),
        ...[ui.flowDrawing(flow.svg, `the ${kind} flow: its steps, gates, rounds and ways back`)].filter((one): one is NonNullable<typeof one> => one !== null),
        <Text color={C.muted}>every gate: {flow.every_gate.join(', ')}</Text>,
        ui.table(
          [{ name: 'stage', width: 10 }, { name: 'gate before', width: 6, isNumber: true }, { name: 'told', width: 5, isNumber: true }, { name: 'gate after', width: 6, isNumber: true },
           { name: 'a pass', width: 6, isNumber: true }, { name: 'runner', width: 6, isNumber: true }, { name: 'back from', width: 18, isWide: true }],
          [
            ...flow.steps.map((one): Cell[] => [
              ui.open(`stage-${one.stage}`, one.stage, () => void update($, detail, () => ({ kind: 'rules-stage', stage: one.stage, back: null }) as Detail)),
              count(one.gate_before), count(one.told), count(one.gate_after), count(one.passed), count(one.decided),
              { text: backFrom(one.stage) || '—', color: C.wait },
            ]),
            [ui.open('stage-outside', 'outside', () => void update($, detail, () => ({ kind: 'rules-stage', stage: 'outside', back: null }) as Detail)), count([]), count([]), count([]), count([]), count(book.outside), { text: '' }],
          ],
        ),
        ...(book.problems.length > 0 ? [ui.banner(C.fail, book.problems)] : []),
      ],
      'Enter on a stage opens its rules · a kind button switches the flow',
    )
  }

  if (current === 'discover') {
    return page(
      [
        ui.section('Discovery', 'which problem is worth solving, and how anyone will know it got better'),
        ui.table(
              [COL.mark, { name: 'topic', width: 20 }, { name: 'title', width: 24, isWide: true }, { name: 'proposed', width: 8, isNumber: true }, { name: 'in backlog', width: 10, isNumber: true }, { name: 'changes', width: 7, isNumber: true }],
              now.topics.map(topic => {
                const held = topic.proposals.filter(p => p.epic).length
                return [
                  ui.mark(held === topic.proposals.length && held > 0 ? 'done' : 'partial'),
                  ui.open(`topic-${topic.topic}`, topic.topic, () => void showDetail($, { kind: 'topic', topic: topic.topic })),
                  { text: topic.title, color: C.muted },
                  { text: String(topic.proposals.length) },
                  { text: String(held), color: held > 0 ? C.done : C.muted },
                  { text: topic.description_changes.length > 0 ? String(topic.description_changes.length) : '—', color: topic.description_changes.length > 0 ? C.wait : C.muted },
                ]
              }),
              'No discovery yet.',
            ),
        ask('discover', 'New topic', 'a problem or a wished deliverable', '/factory-discover'),
      ],
      'Enter on a topic opens it · type a topic, Enter sends it',
    )
  }

  if (current === 'backlog') {
    return page(
      [
        ask('story', 'Write a story', 'what should the product do next?', '/factory-backlog'),
        ask('wish', 'Wish', 'a wish in your words — it becomes a story and runs', '/factory-run'),
        ...((now.wishes ?? []).length > 0
          ? [
              ui.section('Wishes', 'each opens its thread — the words, the draft, its readers, the questions, the release'),
              ui.table(
                [{ name: 'wish', width: 36, isWide: true }, { name: 'what became of it', width: 30, isElastic: true }],
                (now.wishes ?? []).map(wish => [
                  ui.open(`wish-${wish.id}`, wish.words, () => void showDetail($, { kind: 'wish', id: wish.id })),
                  { text: wish.text, color: wish.tone === 'ok' ? C.done : wish.tone === 'bad' ? C.fail : wish.tone === 'ask' ? C.wait : C.muted },
                ]),
              ),
            ]
          : []),
        ui.table(
          [COL.mark, { name: 'epic', width: 26 }, { name: 'progress', width: 10, isElastic: true }, { name: 'delivered', width: 9, isNumber: true }, { name: 'drafts', width: 6, isNumber: true }, COL.outcome],
          status.epics.map(epic => {
            const cells = epicCells(epic)
            return [
              cells.mark,
              ui.open(`epic-${epic.epic}`, epic.title || epic.epic, () => void showDetail($, { kind: 'epic', epic: epic.epic })),
              { node: ui.progress(epic.delivered, epic.total, 10, C.done, true) },
              cells.count,
              cells.drafts,
              cells.outcome,
            ]
          }),
          'The backlog is empty.',
        ),
        ...journeys(),
      ],
      'Enter on an epic opens it',
    )
  }

  if (current === 'run') {
    const log = job.lines.slice(-Math.max(6, rows - 30))
    // a factory another process holds — `factory.sh up`, a terminal — runs on its own: a second runner would only be
    // refused the checkout, so the buttons give way to what it is (dca-factory 0.93.0)
    const held = !isRunning() && status.worker?.alive ? status.worker : null
    return page(
      [
        ui.section('Worker', 'factory.sh run in the background — one stage per process, a gate between them'),
        ...(held ? [<Text color={C.accent}>{held.how === 'up'
          ? (held.backlog
            ? 'The factory is up (factory.sh up) — it works the backlog and the requests; factory.sh down stops the backlog.'
            : 'The factory works the requests (its page is open) — factory.sh up works the backlog off too.')
          : `${held.owner} holds the checkout — a runner started here would be refused.`}</Text>] : []),
        ui.actions([
          !isRunning() && !held && ui.button('run-all', '▶ Run the backlog', () => void runWorker($, 'run the backlog', ['run']), { hotkey: 'r', isPrimary: true }),
          !isRunning() && !held && ui.button('run-watch', '◉ Run & keep watching', () => void runWorker($, 'run and watch', ['run', '--watch']), { hotkey: 'w' }),
          isRunning() && ui.button('stop', '■ Stop', () => void stopWorker($), { hotkey: 'x', isPrimary: true }),
        ]),
        ui.facts([
          {
            text:
              job.state === 'running'
                ? `▶ ${job.label} · ${fmt.time((at - job.startedAt) / 1000)}`
                : job.state === 'ended'
                  ? `■ ${job.label} — ${exitWord(job.code, job.isStopped)}`
                  : 'no worker started from here',
            color: job.state === 'running' ? C.accent : job.code === 0 ? C.done : job.state === 'ended' ? C.wait : C.muted,
          },
          ...status.extra.map(text => ({ text })),
        ]),
        ui.section('Running'),
        ui.table(
          [COL.story(idWidth), { name: 'stage', width: 16 }, { name: 'since', width: 14 }, { name: 'activity', width: 24, isWide: true }],
          status.running.map(running => [
            ui.open(`running-${running.story}`, running.story, () => void openStory($, running.story)),
            { text: running.part ? `${running.stage} · ${running.part}` : running.stage, color: running.interrupted ? C.fail : C.accent, bold: true },
            { text: running.interrupted ? 'interrupted' : running.ago ?? fmt.when(running.since), color: running.interrupted ? C.fail : C.muted },
            { text: running.activity ?? '—', color: C.muted },
          ]),
          'No stage is running.',
        ),
        ...status.running.map(running => ui.chips(stagesOf(now.journals[running.story] ?? []), at, running.story)),
        ...(job.lines.length > 0 || !now.stage
          ? [ui.section('Output', job.lines.length > 0 ? `last ${log.length} lines` : undefined),
             ui.log(log, 'Nothing yet. A worker started here, or any stage that runs, writes its output into this box.')]
          : [ui.section('Output', `${now.stage.story} · ${now.stage.stage}${now.stage.running ? ' — running' : ''}`),
             ui.log(now.stage.lines.slice(-Math.max(6, rows - 30)), 'The stage has written nothing yet.')]),
        <Text color={C.muted}>The worker is a child of this session: ending the session or reloading the mod stops it.</Text>,
      ],
      isRunning() ? 'x stop' : 'r run the backlog · w run & watch',
    )
  }

  if (current === 'decide') {
    const claims = status.claims ?? []
    const findings = status.findings ?? []
    // a wish's questions are answered in its thread, under the backlog
    const pending = now.decisions.filter(record => (record.state === 'open' || record.state === 'draft') && record.place !== 'wish')
    // the engine draws at most 20000 nodes: a long-running backlog holds more findings and records than one pane can
    // carry, and a long finding wraps over dozens of lines — so both lists are cut by the lines they take, not by rows
    const answeredAll = now.decisions.filter(record => !pending.includes(record)).slice(0, Math.max(3, rows - 26))
    const answered = answeredAll.slice(0, ui.within(RECORD_COLUMNS, answeredAll.map(recordRow), ANSWERED_LINES))
    // a story's findings stand together, the story named once: its name opens the findings file
    const storyOrder = [...new Set(findings.map(finding => finding.story))]
    const sortedFindings = [...findings].sort((a, b) => storyOrder.indexOf(a.story) - storyOrder.indexOf(b.story)).slice(0, Math.max(5, rows - 30))
    const shownFindings = sortedFindings.slice(0, ui.within(FINDING_COLUMNS, sortedFindings.map(findingRow), FINDING_LINES))
    return page(
      [
        ui.section('Waiting for you', 'questions a stage may not decide alone, results to look at'),
        ...(pending.length === 0 && waitingCount(status) === 0 ? [<Text color={C.done}>Nothing waits for you.</Text>] : []),
        ...(pending.length > 0 ? [recordTable(pending, null)] : []),
        ...(status.waiting.length > 0
          ? [
              ui.table(
                [COL.mark, COL.story(idWidth), { name: 'what', width: 24, isWide: true }, COL.act],
                status.waiting.map(wait => {
                  const press = waitPress(wait.story, wait.action)
                  return [
                    ui.mark(wait.mark),
                    { text: wait.story, bold: true },
                    { text: press ? wait.what : `${wait.what} — ${wait.action.text}`, color: C.muted },
                    press ? ui.offerCell(`answer-${wait.story}`, wait.action, () => send($, press.command), { isPrimary: true, byClaude: true }, press.label) : {},
                  ]
                }),
              ),
            ]
          : []),
        // Other factories' claims (WP-93/104): taking one away is a person's deliberate act in a terminal — the
        // cockpit shows the command, it offers no button for it.
        ...(claims.length > 0
          ? [
              ui.section('Claimed by other factories', `${claims.filter(claimNeedsPerson).length} for you to look at · from the last fetch`),
              ui.table(
                [COL.mark, COL.story(idWidth), { name: 'held by', width: 24 }, { name: 'for', width: 12 }, { name: 'what to do', width: 30, isWide: true }],
                claims.map(claim => [
                  ui.mark(claimNeedsPerson(claim) ? 'claim' : 'none'),
                  { text: claim.story, bold: true },
                  { text: claim.kind === 'orphan' ? `${claim.who} — orphan` : claim.kind === 'collision' ? `${claim.who} — id collision` : `${claim.who} on ${claim.host}`, color: C.muted },
                  { text: `${claim.age}${claim.stale ? ' — stale?' : ''}`, color: claim.stale ? C.wait : C.muted },
                  { text: [claim.action.text, claim.action.shell].filter(Boolean).join(': '), color: C.muted },
                ]),
              ),
            ]
          : []),
        // The judge's confirmed minors, kept in each story's findings.md until a person or a later story closes them.
        ...(findings.length > 0
          ? [
              ui.section('Open findings', `${findings.length} from the judge${shownFindings.length < findings.length ? ` · the first ${shownFindings.length} shown` : ''} · close one in its file, or hand it to the backlog`),
              ui.table(FINDING_COLUMNS, shownFindings.map(findingRow)),
            ]
          : []),
        ui.section('Answered', `${now.decisions.length - pending.length} records${answered.length < now.decisions.length - pending.length ? ` · the first ${answered.length} shown` : ''}`),
        recordTable(answered, null),
      ],
      'Enter on a record opens it',
    )
  }

  // the factory's order — the newest delivery first; an older pipeline without it lists them as the status does
  const delivered = status.delivered_order
    ? status.delivered_order.map(id => status.rows.find(row => row.story === id)).filter((row): row is Row => Boolean(row))
    : status.rows.filter(row => row.done)
  return page(
    [
      ui.section('Delivered', `${delivered.length} stories · ${fmt.time(delivered.reduce((sum, row) => sum + row.seconds, 0))} worked`),
      // the project's figures, the factory's own line — kill rate, guarded rate, domain findings, corrections
      ...(status.signals?.line ? [ui.fields([{ label: 'signals', text: status.signals.line }], 1)] : []),
      ui.table(
        [COL.story(idWidth), COL.delivered, COL.worked, COL.tokens, COL.cost, COL.epic],
        delivered.map(row => [
          storyCell(row),
          { text: fmt.when(row.delivered), color: C.done },
          { text: fmt.time(row.seconds) },
          { text: fmt.tokens(row.tokens) },
          { text: fmt.cost(row.cost) },
          { text: row.epic, color: C.muted },
        ]),
        'Nothing delivered yet.',
      ),
      ui.section('Epics'),
      ui.table(
        [COL.mark, { name: 'epic', width: 26 }, { name: 'delivered', width: 9, isNumber: true }, COL.outcome, { name: 'journey', width: 20, isWide: true }, { name: 'signals', width: 30, isWide: true }, COL.act],
        status.epics.map(epic => {
          const unguarded = status.journeys.find(hint => hint.epic === epic.epic)
          const cells = epicCells(epic, unguarded)
          return [cells.mark, cells.title, cells.count, cells.outcome, cells.journey, { text: epic.signals?.line ?? '', color: C.muted }, unguarded ? guardCell(unguarded) : {}]
        }),
      ),
    ],
    'Enter on a story opens it',
  )
}
