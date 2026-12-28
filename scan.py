"""Añade a catalog.json los repositorios públicos que publican un APK.

Una app ya anotada no se modifica nunca: su firma queda fijada la primera vez.
"""
import glob, json, os, re, subprocess, tempfile, urllib.error, urllib.request

OWNER = 'D4vRAM369'
API = 'https://api.github.com'
LIMIT = 256 * 1024 * 1024


def get(url, raw=False):
    request = urllib.request.Request(url, headers={'User-Agent': 'D4vRAM-Updater'})
    if url.startswith(API) and os.environ.get('GITHUB_TOKEN'):
        request.add_unredirected_header('Authorization', 'Bearer ' + os.environ['GITHUB_TOKEN'])
    with urllib.request.urlopen(request, timeout=60) as answer:
        data = answer.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise ValueError('archivo mayor de 256 MiB')
    return data if raw else json.loads(data)


def tool(name, *args):
    path = max(glob.glob(os.path.join(os.environ['ANDROID_HOME'], 'build-tools', '*', name)),
               key=lambda p: [int(n) for n in re.findall(r'\d+', p.split(os.sep)[-2])])
    return subprocess.run([path, *args], check=True, capture_output=True, text=True).stdout


def first_apk(repo):
    for release in get(f'{API}/repos/{OWNER}/{repo}/releases?per_page=10'):
        for asset in release['assets']:
            name = asset['name'].lower()
            if name.endswith('.apk') and 'debug' not in name and not release['draft']:
                return asset['browser_download_url']


def identify(repo, url):
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, 'app.apk')
        with open(path, 'wb') as file:
            file.write(get(url, raw=True))
        badging = tool('aapt2', 'dump', 'badging', path)
        certificates = tool('apksigner', 'verify', '--print-certs', path)
    package = re.search(r"^package: name='([\w.]+)'", badging, re.M).group(1)
    signers = set(re.findall(r'certificate SHA-256 digest: ([0-9a-f]{64})', certificates))
    if len(signers) != 1:
        raise ValueError('se esperaba una sola firma')
    return {'repo': repo, 'name': repo,
            'packageName': package, 'sha256': signers.pop().upper()}


def save_icon(repo, branch):
    tree = [f['path'] for f in get(f'{API}/repos/{OWNER}/{repo}/git/trees/{branch}?recursive=1')['tree']]
    for pattern in (r'ic_launcher-playstore\.png$', r'mipmap-xxxhdpi/ic_launcher\.(png|webp)$',
                    r'mipmap-xxhdpi/ic_launcher\.(png|webp)$'):
        found = [p for p in tree if re.search(pattern, p)]
        if found:
            path = urllib.request.quote(min(found, key=len))
            data = get(f'https://raw.githubusercontent.com/{OWNER}/{repo}/{branch}/{path}', raw=True)
            if len(data) <= 1024 * 1024:
                with open(f'icons/{repo}', 'wb') as file:
                    file.write(data)
            return


def main():
    with open('catalog.json', encoding='utf-8') as file:
        catalog = json.load(file)
    failed = False
    page = 1
    while repos := get(f'{API}/users/{OWNER}/repos?type=owner&per_page=100&page={page}'):
        page += 1
        for info in repos:
            repo = info['name']
            if info['private'] or info['fork'] or any(a['repo'] == repo for a in catalog):
                continue
            try:
                url = first_apk(repo)
                if not url:
                    continue
                app = identify(repo, url)
                if any(a['packageName'] == app['packageName'] for a in catalog):
                    print(f'{repo}: su paquete ya pertenece a otra app, se omite')
                    continue
                save_icon(repo, info['default_branch'])
                catalog.append(app)
                print(f'{repo}: añadida ({app["packageName"]})')
            except (urllib.error.URLError, subprocess.CalledProcessError, ValueError, AttributeError) as error:
                failed = True
                print(f'::error::{repo}: {error}')
    with open('catalog.json', 'w', encoding='utf-8') as file:
        file.write(json.dumps(catalog, ensure_ascii=False, indent=2) + '\n')
    return failed


if __name__ == '__main__':
    # El aviso de fallo se deja para el final, para guardar lo que sí funcionó.
    if main():
        open('.failed', 'w').close()
