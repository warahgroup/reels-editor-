import { bundle } from '@remotion/bundler';
import path from 'node:path';
const here = import.meta.dirname;
console.log(await bundle({ entryPoint: path.join(here, 'src/index.tsx'), outDir: path.join(here, 'build') }));
