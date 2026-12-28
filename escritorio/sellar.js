// Pone icono, nombre y versión al ejecutable.
const fs = require('fs'), path = require('path'); const { load } = { load: () => import(require.resolve('resedit', { paths: [process.env.RESEDIT || '/tmp/c/re'] })) };
(async () => {
  const R = await load(), f = process.argv[2], exe = R.NtExecutable.from(fs.readFileSync(f)), res = R.NtExecutableResource.from(exe), v = require('./package.json').version.split('.').map(Number);
  const ico = R.Data.IconFile.from(fs.readFileSync(path.join(__dirname, 'icono.ico'))), g = R.Resource.IconGroupEntry.fromEntries(res.entries)[0];
  R.Resource.IconGroupEntry.replaceIconsForResource(res.entries, g.id, g.lang, ico.icons.map((i) => i.data));
  const vi = R.Resource.VersionInfo.fromEntries(res.entries)[0]; vi.setFileVersion(...v, 0, 1033); vi.setProductVersion(...v, 0, 1033);
  for (const l of vi.getAllLanguagesForStringValues()) vi.setStringValues(l, { ProductName: 'ULTRON PRIME', FileDescription: 'ULTRON PRIME', CompanyName: 'ULTRON', OriginalFilename: 'ULTRON PRIME.exe', InternalName: 'ULTRON PRIME', LegalCopyright: 'Incluye Electron, Python y whisper.cpp con sus licencias' });
  vi.outputToResourceEntries(res.entries); res.outputResource(exe); fs.writeFileSync(f, Buffer.from(exe.generate())); console.log('ejecutable sellado');
})().catch((e) => { console.error(e); process.exit(1); });
