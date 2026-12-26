import { expect, test } from 'claude-code/testing'

import { declarations, searched } from '../hooks/search'

const names = (command: string) => searched(command).symbols.join()

test('names are taken from grep, rg and git grep patterns', () => {
  expect(names('grep -rn "loadConfig" src')).toBe('loadConfig')
  expect(names(String.raw`rg -n '\bexpand\b' src tests`)).toBe('expand')
  expect(names(String.raw`git grep -nE "class DeviceBarrier|DeviceBarrier\(" -- '*.kt'`)).toBe('DeviceBarrier')
  expect(names('ls && grep -e one_two -e Three . ; echo hi')).toBe('one_two,Three')
})

test('a grep on another command, or no grep, gives nothing', () => {
  expect(names('npm test | grep FAILED')).toBe('')
  expect(names('cat src/loadConfig.ts')).toBe('')
  expect(names('git log --grep=loadConfig')).toBe('')
})

test('the folder the search runs in is followed', () => {
  expect(searched('cd /a/b && grep -rn thing .').folder).toBe('/a/b')
  expect(searched('git -C /a/c grep -n thing').folder).toBe('/a/c')
  expect(searched('grep -rn thing .').folder).toBe(undefined)
})

test('declarations are told from usages in each language', () => {
  const rows = [
    'a.ts\x001\x00export async function run(x) {', 'a.ts\x002\x00  run(1)', 'a.ts\x003\x00  const run = 1',
    'a.ts\x004\x00export const run = 1', 'b.py\x005\x00    def run(self):', 'c.rs\x006\x00pub(crate) fn run() {}',
    'd.kt\x007\x00suspend fun <T> Flow<T>.run() {', 'd.kt\x008\x00// class run', 'd.kt\x009\x00class runner',
  ].join('\n')
  const found = declarations(rows, ['run'], '/p')
  expect(found.map(p => `${p.path}:${p.line}:${p.character}`).join()).toBe(
    '/p/a.ts:1:23,/p/a.ts:4:14,/p/b.py:5:9,/p/c.rs:6:15,/p/d.kt:7:25',
  )
})
