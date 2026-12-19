/**
 * Bundled skill provider for in-place video compression.
 *
 * The skill teaches the four-step workflow (plan -> compress -> verify ->
 * clean up) that the scripts under `assets/scripts` implement.
 *
 * @module @local/video-compress
 */

import { readFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'

/** Provider name shown in the skill catalog. */
const PROVIDER_NAME = 'video-compress'

/** Rank used by bundled skills (kept local so the package has no runtime deps). */
const BUNDLED_SKILL_RANK = 600

const SKILL_BODY_URL = new URL('../assets/video-compress.md', import.meta.url)

const RESOURCE_BASE = {
  kind: 'directory',
  path: fileURLToPath(new URL('../assets/', import.meta.url)),
}

const CANDIDATE = {
  name: 'video-compress',
  description: '原地压缩视频目录：先出多档方案与预估（含抽样画质对比），用户选档后并行 NVENC 原地替换，再逐文件校验、生成前后对比图并清理中间文件。当用户给出视频目录并要求压缩、或要求"压缩前后对比"时使用。',
  invocation: {
    modelInvocable: true,
    userInvocable: true,
  },
  provider: PROVIDER_NAME,
  source: 'bundled',
  resourceBase: RESOURCE_BASE,
  rank: BUNDLED_SKILL_RANK,
  locator: SKILL_BODY_URL,
}

const provider = {
  name: PROVIDER_NAME,
  list: () => Promise.resolve([CANDIDATE]),
  async get() {
    return {
      name: CANDIDATE.name,
      description: CANDIDATE.description,
      invocation: CANDIDATE.invocation,
      provider: CANDIDATE.provider,
      source: CANDIDATE.source,
      resourceBase: RESOURCE_BASE,
      content: await readFile(SKILL_BODY_URL, 'utf8'),
    }
  },
}

/** Cordis plugin name. */
export const name = 'video-compress'

/** Service required by the bundled provider. */
export const inject = ['skills']

/** Register the bundled `video-compress` skill provider. */
export function apply(ctx) {
  ctx.skills.registerProvider(() => provider)
}
