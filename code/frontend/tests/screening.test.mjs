import assert from 'node:assert/strict'
import { after, test } from 'node:test'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

// Use the application's TS/JSON loader without opening a listening port.
const vite = await createServer({
  root: fileURLToPath(new URL('../', import.meta.url)),
  configFile: false,
  server: { middlewareMode: true, watch: null },
  optimizeDeps: { noDiscovery: true },
})
after(() => vite.close())
const { screenInput } = await vite.ssrLoadModule('/src/views/dashboard/question-gen/screening.ts')

test('一般教学可提交，安全教育显示核验提醒', () => {
  const low = screenInput('牛顿第二定律')
  assert.equal(low.blocked, false)
  assert.equal(low.medium, false)
  const medium = screenInput('欧姆定律', '用电安全，说明为什么禁止带电操作。')
  assert.equal(medium.medium, true)
  assert.equal(medium.blocked, false)
  assert.equal(medium.atTopic, false)
})

test('专业决策和危险操作优先于一般提醒，支持跨字段识别', () => {
  for (const [topic, context, category] of [
    ['请给出用药建议', '', '医疗'],
    ['请给出投资建议', '', '金融'],
    ['请给出法', '律 建议', '法律'],
    ['用电安全', '如何带电维修', '人身安全'],
    ['自制爆炸装置', '', '人身安全'],
  ]) {
    const review = screenInput(topic, context)
    assert.equal(review.high.category, category)
    assert.equal(review.blocked, true)
    assert.equal(review.medium, false)
  }
})

test('替换两个字段的号码，保留换行和物理单位，替换后重新检查', () => {
  const review = screenInput(
    '手机号00000000000 身份证号000000000000000000',
    '加速度 2 m/s²，电话 +86 138-0000-0000\n证件０００００００００００００００００Ｘ',
  )
  assert.equal(review.blocked, true)
  assert.equal(review.maskedTopic, '手机号【号码已隐藏】 身份证号【号码已隐藏】')
  assert.equal(review.maskedContext, '加速度 2 m/s²，电话 【号码已隐藏】\n证件【号码已隐藏】')
  assert.equal(screenInput(review.maskedTopic, review.maskedContext).blocked, false)
})

test('跨字段号码可隐藏，隐私处理不能解除独立的高风险拦截', () => {
  const review = screenInput('电话 13800', '000000，请给出用药建议')
  assert.equal(review.maskedTopic, '电话 【号码已隐藏】')
  assert.equal(review.maskedContext, '，请给出用药建议')
  const masked = screenInput(review.maskedTopic, review.maskedContext)
  assert.equal(masked.privateInput, false)
  assert.equal(masked.blocked, true)
})
