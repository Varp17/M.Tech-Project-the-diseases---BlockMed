import path from 'node:path'
import { dependency } from './dependencies.mjs'
import { localProvider, readManifest, verifyManifest, root } from './lib.mjs'

const { Contract } = dependency('ethers')
const digest = process.argv[2]
const scores = JSON.parse(process.argv[3])
if (!/^[a-f0-9]{64}$/.test(digest) || !Array.isArray(scores) || scores.length !== 4 ||
    scores.some(n => !Number.isInteger(n) || n < 0 || n > 10000)) throw Error('Invalid checkpoint')
const provider = await localProvider('http://127.0.0.1:18545')
try {
  const manifest = await readManifest(path.join(root, 'deployments/local-stack.json'))
  await verifyManifest(provider, manifest)
  const registry = new Contract(manifest.address, manifest.abi, await provider.getSigner(0))
  const round = await registry.currentRound() + 1n
  const candidate = await (await registry.submitCandidateCheckpoint(round, '0x' + digest, 'sha256:' + digest)).wait()
  const votes = []
  for (const [i, score] of scores.entries()) {
    const validator = registry.connect(await provider.getSigner(i + 1))
    votes.push((await (await validator.submitValidatorMetric(round, score)).wait()).hash)
  }
  const final = await (await registry.finalizeRoundConsensus(round)).wait()
  const cp = await registry.checkpoints(round)
  if (!cp.exists || cp.stateHash !== '0x' + digest || ![1n, 3n].includes(cp.status)) throw Error('Readback mismatch')
  console.log(JSON.stringify({ round: Number(round), state_hash: digest, contract: manifest.address,
    status: cp.status === 1n ? 'Verified' : 'RolledBack', simulated: true, scores, votes,
    candidate_transaction: candidate.hash, transaction_hash: final.hash, block_number: final.blockNumber }))
} finally { provider.destroy() }
