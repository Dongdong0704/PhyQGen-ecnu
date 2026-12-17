import rules from '../../../../../backend/resources/generation_screening.json'

const numbers = new RegExp(rules.number, 'gu')
const caution = new RegExp(rules.caution, 'u')
const highRisk = rules.high.map(({ patterns, ...notice }) => ({
  pattern: new RegExp(patterns.join('|'), 'u'),
  ...notice,
}))

function compact(text: string) {
  return text.normalize('NFKC').toLowerCase().replace(/[\s\p{Cf}]/gu, '')
}

export function screenInput(topic: string, context = '') {
  // Keep offsets in the original text so redaction never normalizes units like m/s².
  const input = topic + '\n' + context
  const masked = input.replace(numbers, (match, offset: number) => {
    // Preserve the field boundary even if a number was split between the two inputs.
    const crossesFields = offset <= topic.length && offset + match.length > topic.length
    return crossesFields ? '【号码已隐藏】\n' : '【号码已隐藏】'
  })
  const [maskedTopic, ...lines] = masked.split('\n')
  const maskedContext = lines.join('\n')
  const combined = compact(input)
  const high = highRisk.find(({ pattern }) => pattern.test(combined))
  const medium = !high && caution.test(combined)
  const privateInput = masked !== input
  const atTopic = privateInput
    ? maskedTopic !== topic
    : (high?.pattern ?? caution).test(compact(topic))
  return {
    maskedTopic,
    maskedContext,
    privateInput,
    high,
    medium,
    blocked: privateInput || !!high,
    atTopic,
  }
}
