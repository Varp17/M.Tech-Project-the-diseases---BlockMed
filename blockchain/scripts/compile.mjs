import fs from 'node:fs/promises'
import path from 'node:path'
import { compile, root } from './lib.mjs'

const artifact = await compile()
await fs.mkdir(path.join(root, 'build'), { recursive: true })
await fs.writeFile(path.join(root, 'build', 'ModelRegistry.json'), JSON.stringify(artifact, null, 2))
console.log(`Compiled ${artifact.contract_name} with ${artifact.compiler}; source SHA-256 ${artifact.source_sha256}`)
