import { after, before, test } from 'node:test'
import assert from 'node:assert/strict'
import { dependency } from '../scripts/dependencies.mjs'
import { compile, deploy, deploymentManifest } from '../scripts/lib.mjs'

const ganache = dependency('ganache')
const { BrowserProvider, parseEther, id } = dependency('ethers')
let artifact
before(async () => { artifact = await compile() })

async function fixture() {
  const rpc = ganache.provider({ chain: { chainId: 31337, hardfork: 'shanghai' },
    wallet: { deterministic: true, totalAccounts: 7 }, logging: { quiet: true } })
  const provider = new BrowserProvider(rpc, undefined, { pollingInterval: 10, cacheTimeout: -1 })
  const signers = await Promise.all(Array.from({ length: 7 }, (_, index) => provider.getSigner(index)))
  const registry = await deploy(signers[0], artifact)
  for (const signer of signers.slice(1, 5)) {
    await (await registry.connect(signer).registerHospital(false, { value: parseEther('2') })).wait()
    await (await registry.setValidator(await signer.getAddress(), true)).wait()
  }
  return { rpc, provider, signers, registry, close: async () => { provider.destroy(); await rpc.disconnect() } }
}
const hash = number => id(`synthetic-checkpoint-fixture-${number}`)
const submit = async (registry, number) => (await registry.submitCandidateCheckpoint(number, hash(number), `sha256:fixture-${number}`)).wait()
const vote = async (registry, signer, round, accuracy) => (await registry.connect(signer).submitValidatorMetric(round, accuracy)).wait()

test('unique permissioned votes, existing rounds, bounded metrics and measured rollback', async () => {
  const f = await fixture()
  try {
    const { registry: r, signers: s } = f
    await assert.rejects(() => s[5] && r.connect(s[5]).registerHospital(true, { value: parseEther('2') }))
    await assert.rejects(() => r.connect(s[1]).setValidator(s[5].address, true))
    await assert.rejects(() => r.setValidator(s[5].address, true))
    await assert.rejects(() => r.connect(s[1]).submitValidatorMetric(0, 9000))
    await assert.rejects(() => r.finalizeRoundConsensus(0))
    await submit(r, 1)
    assert.equal(await r.roundCommitteeSize(1), 4n)
    assert.equal(await r.roundQuorum(1), 3n)
    await assert.rejects(() => r.connect(s[5]).submitValidatorMetric(1, 9000))
    await assert.rejects(() => r.connect(s[1]).submitValidatorMetric(1, 10001))
    await vote(r, s[1], 1, 9000)
    await assert.rejects(() => r.connect(s[1]).submitValidatorMetric(1, 9000))
    assert.equal(await r.voteCount(1), 1n)
    await vote(r, s[2], 1, 8000)
    await assert.rejects(() => r.finalizeRoundConsensus(1))
    await vote(r, s[3], 1, 8500)
    await (await r.finalizeRoundConsensus(1)).wait()
    assert.equal((await r.checkpoints(1)).medianAccuracy, 8500n)
    assert.equal(await r.latestVerifiedRound(), 1n)
    await assert.rejects(() => r.connect(s[4]).submitValidatorMetric(1, 9000))
    await assert.rejects(() => r.finalizeRoundConsensus(1))
    await submit(r, 2)
    for (const signer of s.slice(1, 4)) await vote(r, signer, 2, 7000)
    await (await r.finalizeRoundConsensus(2)).wait()
    assert.equal((await r.checkpoints(2)).status, 3n)
    assert.equal(await r.latestVerifiedRound(), 1n)
    await submit(r, 3)
    assert.equal((await r.checkpoints(3)).parentVerifiedRound, 1n)
  } finally { await f.close() }
})

test('committee changes and new candidates cannot bypass an open round; cancellation cannot certify', async () => {
  const f = await fixture()
  try {
    const { registry: r, signers: s } = f
    await assert.rejects(() => r.submitCandidateCheckpoint(1, `0x${'00'.repeat(32)}`, 'sha256:x'))
    await assert.rejects(() => r.submitCandidateCheckpoint(1, hash(1), ''))
    await assert.rejects(() => r.connect(s[1]).submitCandidateCheckpoint(1, hash(1), 'sha256:x'))
    assert.equal(await r.currentRound(), 0n)
    await submit(r, 1)
    await assert.rejects(() => r.setValidator(s[1].address, false))
    await assert.rejects(() => submit(r, 2))
    await assert.rejects(() => r.slashMaliciousHospital(s[1].address, 1, 1))
    await vote(r, s[1], 1, 0)
    await assert.rejects(() => r.connect(s[1]).submitValidatorMetric(1, 1))
    await assert.rejects(() => r.connect(s[1]).cancelRound(1))
    await (await r.cancelRound(1)).wait()
    assert.equal((await r.checkpoints(1)).status, 2n)
    assert.equal(await r.latestVerifiedRound(), 0n)
    await assert.rejects(() => r.finalizeRoundConsensus(1))
    await submit(r, 2)
  } finally { await f.close() }
})

test('even-size median averages middle scores and invalid slashing is rejected', async () => {
  const f = await fixture()
  try {
    const { registry: r, signers: s } = f
    await assert.rejects(() => r.slashMaliciousHospital(s[5].address, 0, 1))
    await assert.rejects(() => r.slashMaliciousHospital(s[1].address, 0, 1))
    await assert.rejects(() => r.slashMaliciousHospital(s[1].address, parseEther('3'), 1))
    await assert.rejects(() => r.slashMaliciousHospital(s[1].address, 1, 0))
    await assert.rejects(() => r.slashMaliciousHospital(s[1].address, 1, 10001))
    await submit(r, 1)
    for (let index = 1; index <= 4; index++) await vote(r, s[index], 1, [8000, 8100, 9000, 10000][index - 1])
    await (await r.finalizeRoundConsensus(1)).wait()
    assert.equal((await r.checkpoints(1)).medianAccuracy, 8550n)
    await (await r.slashMaliciousHospital(s[1].address, parseEther('.5'), 2)).wait()
    await submit(r, 2)
    assert.equal(await r.roundCommitteeSize(2), 3n)
    await assert.rejects(() => r.connect(s[1]).submitValidatorMetric(2, 9000))
    await (await r.cancelRound(2)).wait()
    await (await r.releaseQuarantine(s[1].address)).wait()
    await (await r.setValidator(s[1].address, false)).wait()
    await (await r.connect(s[1]).withdrawStake()).wait()
    assert.equal((await r.hospitals(s[1].address)).stake, 0n)
  } finally { await f.close() }
})

test('actual deployed runtime, receipt and checkpoint readback produce a nonsecret manifest', async () => {
  const f = await fixture()
  try {
    const manifest = await deploymentManifest(f.provider, f.registry, artifact)
    assert.equal(manifest.chain_id, 31337)
    assert.equal(manifest.network_type, 'local_development')
    assert.equal(manifest.real_funds, false)
    assert.match(manifest.runtime_code_sha256, /^[a-f0-9]{64}$/)
    assert.equal(JSON.stringify(manifest).includes('privateKey'), false)
    await submit(f.registry, 1)
    const checkpoint = await f.registry.checkpoints(1)
    assert.equal(checkpoint.stateHash, hash(1))
    assert.equal(checkpoint.exists, true)
    assert.equal(checkpoint.status, 0n)
  } finally { await f.close() }
})
