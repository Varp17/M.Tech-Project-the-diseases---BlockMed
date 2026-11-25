import { createRequire } from 'node:module'
import path from 'node:path'

// Optional external node_modules path is useful when the workspace drive is
// constrained. Normal `npm ci` uses the lockfile beside blockchain/package.json.
const modules = process.env.BLOCKMED_BLOCKCHAIN_NODE_MODULES
const require = createRequire(modules ? path.join(path.resolve(modules), '..', 'package.json') : import.meta.url)
export const dependency = name => require(name)
