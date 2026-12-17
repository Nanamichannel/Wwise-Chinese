"""Localize a fresh independent Wwise Authoring copy on Windows.

The caller creates the staging copy, updates the install metadata, and handles
cleanup on failure. No project files or Launcher settings are accessed here.
"""
import ctypes as c
from ctypes import wintypes as w
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import struct
from xml.dom import minidom
from xml.sax.saxutils import escape, unescape

HERE = Path(__file__).resolve().parent
BIN = Path('x64/Release/bin')
# Hashes of the two English executables used to verify the caption layouts.
EXE_HASHES = {
    '2024.1.19.9223': 'fd799bfee1e69c0aa555ce54ea5ddaebd35665a24e01321b14db8a11d88cbdfa',
    '2026.1.5.9357': '7a3ea22c2d42efbda5d81f8273a0eb658ba367292773a8eb32db1990cf89a858',
}
CORE = ('Wwise.exe', 'WwiseUI.dll', 'WwiselibUI.dll', 'SoundBanksManagementUI.dll',
        'AudioFilesManagementUI.dll')
OBJECTS = Path('Data/WObjects/WObjects.xml')


def target_file(dest, rel):
    """Only write to ordinary, unshared files in the copy."""
    path = dest / rel
    if (not path.is_file() or path.resolve(strict=True) != path
            or not path.is_relative_to(dest) or path.stat().st_nlink != 1):
        raise RuntimeError(f'副本中缺少文件或文件被重定向、共享，已停止。{rel}')
    return path


def norm(s):
    return ' '.join(s.split()).casefold()


def key(s):
    return norm(s).removesuffix('...').removesuffix('…')


class Glossary:
    """The portable dictionaries already split ambiguous terms by UI context."""
    def __init__(self, version):
        file = HERE / 'data' / (version + '.json')
        self.parts = json.loads(file.read_text(encoding='utf-8-sig'))
        self.counts = Counter()
        for part in ('menu', 'dialog', 'views', 'object', 'plugin', 'dynamic', 'group'):
            if not isinstance(self.parts.get(part), dict) or not self.parts[part]:
                raise ValueError(f'词典缺少必要内容。{part}')
            for en, zh in self.parts[part].items():
                if not en or not zh or any(ch in zh for ch in '\r\n\t\0<>'):
                    raise ValueError(f'无效词条。{part} / {en}')

    def lookup(self, en, part):
        return self.parts[part].get(key(en))

    def hit(self, en, part):
        self.counts[part, key(en)] += 1


def same_fields(en,zh):
    fmt=r'%(?:\d+\$)?[-+.#0-9]*[a-zA-Z]|\{\d+(?::[^}]+)?\}'
    return sorted(re.findall(fmt,en))==sorted(re.findall(fmt,zh))


PROFILER=('Start-Stop Capture','Toggle Show Live Data','Save Profiler Session...', 'Go to Next Frame',
          'Go to Previous Frame','Sync All Filters','Clear All Filters','Show Remote Connection',
          'Show Profiler Settings')
HELP=('Wwise Help\tHelp','Contextual Help\tShowContextualHelp','Wwise SDK Documentation',
      'Documentation Source','Documentation Language','Report a Bug','Wwise Q&&A','Contact Audiokinetic',
      'End-User License Agreement...','Legal Notices...','&About Wwise...')
FORMATS=tuple(x+'\t%s' for x in PROFILER)+HELP


MORE_FORMATS=('Load Profiler Session...\t%s','Find Similar\tAddMediaPoolAudioSimilarityFilter',
              'Database Settings...\tShowMediaPoolDatabaseSettings','Show in Media Pool\tShowMediaPool',
              'Find Similar in Media Pool\tFindSimilarInMediaPool','Include Selection\tIncludeMediaPoolFilter',
              'Exclude Selection\tExcludeMediaPoolFilter')


k = c.WinDLL('kernel32', use_last_error=True)
H, P, U, W, B = w.HANDLE, c.c_void_p, w.DWORD, w.WORD, w.BOOL
def api(name, ret, *params):
    f = getattr(k, name)
    f.restype, f.argtypes = ret, params
    return f
load = api('LoadLibraryExW', H, w.LPCWSTR, H, U)
free = api('FreeLibrary', B, H)
enum_names = api('EnumResourceNamesW', B, H, P, P, P)
enum_langs = api('EnumResourceLanguagesW', B, H, P, P, P, P)
find = api('FindResourceExW', H, H, P, P, W)
size = api('SizeofResource', U, H, H)
get = api('LoadResource', H, H, H)
lock = api('LockResource', P, H)
begin = api('BeginUpdateResourceW', H, w.LPCWSTR, B)
update = api('UpdateResourceW', B, H, P, P, W, P, U)
end = api('EndUpdateResourceW', B, H, B)
def check(value):
    if not value:
        raise c.WinError(c.get_last_error())
    return value

def resources(file):
    # LOAD_LIBRARY_AS_DATAFILE_EXCLUSIVE | LOAD_LIBRARY_AS_IMAGE_RESOURCE: read resources only.
    lib=check(load(str(file),None,0x60))
    names, langs, data = [], [], {}
    @c.WINFUNCTYPE(B,H,P,P,P)
    def onname(h,t,n,p):
        names.append((n or 0) if (n or 0)<=65535 else c.wstring_at(n))
        return True
    @c.WINFUNCTYPE(B,H,P,P,W,P)
    def onlang(h,t,n,l,p):
        langs.append(l)
        return True
    try:
        for typ in (4,5):
            names.clear()
            if not enum_names(lib,typ,onname,None):
                error = c.get_last_error()
                # Optional plug-ins may have neither menus nor dialogs.
                if error not in (1812, 1813):
                    raise c.WinError(error)
                continue
            for name in names:
                ptr=c.c_wchar_p(name) if isinstance(name,str) else name
                langs.clear()
                check(enum_langs(lib,typ,ptr,onlang,None))
                for lang in langs:
                    r=check(find(lib,typ,ptr,lang))
                    data[typ,name,lang]=c.string_at(check(lock(check(get(lib,r)))),size(lib,r))
    finally:
        free(lib)
    return data

def apply_resources(file, changes):
    handle=check(begin(str(file),False))
    try:
        for (typ,name,lang),buf in changes.items():
            ptr=c.c_wchar_p(name) if isinstance(name,str) else name
            check(update(handle,typ,ptr,lang,buf,len(buf)))
    except BaseException:
        end(handle,True)
        raise
    check(end(handle,False))
    data=resources(file)
    if any(data[key]!=buf for key,buf in changes.items()):
        raise RuntimeError('Resource verification failed: '+file.name)

class Template:
    """Respect dialog alignment, command IDs, font names and non-text control data."""
    def __init__(self,data,translate):
        self.data,self.tr,self.pos,self.out=data,translate,0,bytearray()

    def word(self,offset=0):
        return struct.unpack_from('<H', self.data, self.pos+offset)[0]

    def take(self,n):
        if self.pos+n>len(self.data): raise ValueError('truncated template')
        self.out.extend(self.data[self.pos:self.pos+n])
        self.pos+=n

    def align(self):
        self.pos+=-self.pos%4
        self.out.extend(b'\0'*(-len(self.out)%4))

    def field(self,visible=False):
        if self.word()==65535:
            self.take(4)
            return
        start=self.pos
        while self.word(): self.pos+=2
        text=self.data[start:self.pos].decode('utf-16le')
        self.pos+=2
        if visible and text: text=self.tr(text)
        self.out.extend((text+'\0').encode('utf-16le'))

    def dialog(self):
        ex=self.word()==1 and self.word(2)==65535
        style=struct.unpack_from('<I',self.data,12 if ex else 0)[0]
        count=self.word(16 if ex else 8)
        self.take(26 if ex else 18)
        self.field()
        self.field()
        self.field(True)
        if style&0x40:
            self.take(6 if ex else 2)
            self.field()
        for _ in range(count):
            self.align()
            self.take(24 if ex else 18)
            self.field()
            self.field(True)
            n=self.word()
            self.take(2+n if ex else max(2,n))

    def menu(self):
        if self.word()!=0: raise ValueError('extended menu')
        self.take(4+self.word(2))
        while self.pos+2<len(self.data):
            flags=self.word()
            self.take(2 if flags&16 else 4)
            self.field(True)

    def convert(self,typ):
        if typ==4: self.menu()
        else: self.dialog()
        if len(self.data)-self.pos>3: raise ValueError('trailing fields')
        self.take(len(self.data)-self.pos)
        return bytes(self.out)


def convert_label(s,words,menu=False,part=None):
    if not s or any(mark in s for mark in ['=','<','>PLACEHOLDER']) or norm(s) in (
        'first','last','do not erase','combo','caption','static','objectbar','button','dialog'):
        return s
    if not menu and s=='Windows': return s
    name,tab,cmd=s.partition('\t') if menu else (s,'','')
    m=re.search(r'(?<!&)&([A-Za-z0-9])',name)
    label=re.sub(r'(?<!&)&(?!&)', '',name).replace('&&','&').strip()
    part=part or ('menu' if menu else 'dialog')
    split=re.fullmatch(r'(.*?)(\s*(?:\.{3}|…|:|>>|<<|»))',label,re.S)
    plain,tail=(split[1],split[2]) if split else (label,'')
    source=plain if words.lookup(plain,part) else label
    trans=words.lookup(source,part)
    if not trans or trans==label: return s
    if not same_fields(label,trans):return s
    if m: trans+='(&'+m[1].upper()+')'
    words.hit(source,part)
    return trans+tail+tab+cmd

def xml_label(value,words,part):
    translated=words.lookup(value,part)
    if translated:
        words.hit(value,part)
        return translated
    return value

def xml_file(src,dest,rel,words,stats):
    allowed=('DisplayName','ShortDisplayName','DisplayGroup','DisplayCategory')
    # Preserve the author's XML declaration, whitespace, line endings and empty tags.
    raw=(src/rel).read_bytes().decode('utf-8')
    attr=re.compile(r'\b(DisplayName|ShortDisplayName|DisplayGroup|DisplayCategory)="([^"]*)"')
    def replace(m):
        node=raw[raw.rfind('<',0,m.start()):m.start()]
        if re.match(r'<\w*Plugin\b',node): return m[0]
        key,a=m.groups()
        value=unescape(a,{'&quot;':'"','&apos;':"'"})
        if key=='DisplayGroup' and value.startswith('#'):return m[0]
        if key=='DisplayGroup' and rel.name=='WObjects.xml':
            # The property editor splits a group path at each slash. Localize identical
            # prefixes identically so nested entries stay with the original parent.
            parts=value.split('/')
            labels=[words.lookup(s,'group') or s for s in parts]
            if any('/' in s for s in labels): raise ValueError(value)
            b='/'.join(labels)
            if b!=value:
                for s,t in zip(parts,labels):
                    if s!=t:words.hit(s,'group')
                stats['extra_group_segments']+=sum(s!=t for s,t in zip(parts,labels))-1
        elif value.startswith(('/','---/')):
            return m[0]  # Wwise event action paths include special menu separators.
        else:
            b=xml_label(value,words,'object' if rel.name=='WObjects.xml' else 'plugin')
        if b==value: return m[0]
        stats['object_labels' if rel.name=='WObjects.xml' else 'plugin_labels']+=1
        return key+'="'+escape(b,{'"':'&quot;'})+'"'
    dst=target_file(dest, rel)
    dst.write_bytes(attr.sub(replace,raw).encode('utf-8'))
    def semantic_tree(d):
        return [(n.tagName,sorted((k,v) for k,v in n.attributes.items() if k not in allowed),
            tuple(t.data for t in n.childNodes if t.nodeType==t.TEXT_NODE and t.data.strip()))
            for n in d.getElementsByTagName('*')]
    if semantic_tree(minidom.parse(str(dst)))!=semantic_tree(minidom.parse(str(src/rel))):
        raise RuntimeError('Unexpected changes to non-display XML: '+str(rel))


# Only these per-view captions in the 2024.1.19 Windows build are display labels.
# Never translate serialized view IDs, project paths, or the Wwise object model.
VIEW_CAPTIONS = {
    'AttenuationView': ('Attenuation Editor|Editors|Distance|Obstruction|Occlusion|Diffraction|Transmission|'
                        'Property|Curve|Color|Link|Change Curve Type|Use Distance volume|'
                        'Use Project Obstruction|Use Project Occlusion|Use Project Diffraction|Use Project Transmission|'
                        'Scaled Distance|Output Bus volume|Auxiliary send volumes (Game-defined)|'
                        'Auxiliary send volumes (User-defined)|Low-pass filter|High-pass filter|Spread|Focus|'
                        'Volume|None|Custom|Objects using this Attenuation ({0:d})|'
                        'Refresh the list of objects using this Attenuation.'),
    'AudioDeviceView': 'Audio Device Editor|Editors',
    'ContextualHelpView': ('Utilities|If the selection has a corresponding Help documentation, this view displays it.|'
                           'The current selection does not seem to have a corresponding Help entry.'),
    'ControlSurfaceBindingView': 'Control Surface Bindings|Utilities',
    'ConversionView': ('Conversion Settings Editor|Editors|Name|Path|Audio Source|Orig. Chan.|Conv. Chan.|'
                       'Original Size|Converted Size|Size Ratio|Duration|Bandwidth|Platform|Channels|L-R mix|'
                       'Sample Rate|Min Sample Rate|Max Sample Rate|Format|Quality|Adv.'),
    'Details': 'Utilities',
    'DialogueEventView': 'Dialogue Event Editor|Editors',
    'EffectView': 'Effect Editor|Editors',
    'EventViewer': 'Event Viewer|Utilities',
    'GameProfiler': ('Capture Log|Game Sync Monitor|Profiler|Performance Monitor|Advanced Profiler|'
                     'Voice Monitor|Meter|Audio Device Meter|Loudness Meter|Voice Explorer|Capture Log Options'),
    'GameProfiler3D': ('Audio Object 3D Viewer|Audio Object Metadata|Audio Object Meter|Audio Object List|'
                       'Game Object 3D Viewer|Profiler|Spatial Audio Object View|'
                       'Game Object 3D Viewer Options|Audio Object 3D Viewer Options'),
    'IntegrityReport': 'Integrity Report|Utilities|Object Name|Status|Comments/Suggestions|Hierarchy',
    'MetadataView': 'Metadata Editor|Editors',
    'MiscView': 'Master-Mixer Console|Editors|Utilities|Logs|Name|Before|After|Color|Message',
    'MixingDeskView': 'Editors',
    'Modifiers': 'Randomizer|Editors',
    'ModulatorView': 'Modulator Editor|Editors',
    'MusicView': ('Music Fade Editor|Editors|Music Segment Editor|Music Playlist Editor|'
                  'Music Switch Editor|MIDI Keymap Editor|Random Type|Weight|Loop Count'),
    'ObjPaneView': 'Contents Editor|Editors|Name|Audio File|Make-Up Gain|Duration|Notes|MIDI File',
    'PastePropertiesView': 'Utilities',
    'PositioningView': 'Speaker Panner|Editors|Position Editor (3D Automation)|Path Name|Duration',
    'ProfilerStats': 'Profiler Statistics|Profiler',
    'ProjectExplorer': 'Project Explorer|Search%s',
    'ProjectGraphView': 'Utilities|Editors',
    'PropView': ('Blend Track Editor|Editors|Event Editor|Bus Status|HDR Meter|'
                 'Random-Sequence Editor|States|Effects|Metadata|Transitions|Stingers|Auto-Ducking|'
                 'State Group Editor|Switch Group Editor|State Editor|Switch Editor|Game Parameter Editor|'
                 'Trigger Editor|Switch Container Editor|Property Editor (Deprecated)|Mode|'
                 'From|To|Time|Bi-directional Transition|Assigned Objects|Target Bus|Volume|Fade Out|Fade In|'
                 'Curve|Target Property|Original|Converted|File Path|Channels|Sample Rate|File Size|Duration|'
                 'Bandwidth|Format|Type|Name|Edit|Play 1st Only|Continue Playing|Fade-in Time|Fade-out Time|'
                 'Create New Attenuation|Attenuation (Custom)|Change Attenuation Mode|Only Show Modified|'
                 'Show/Hide Category Filters|No results for the current search.|All|Weight'),
    'QueryView': 'Query Editor|Utilities',
    'Replay': 'Replay|Profiler',
    'SoundBanksView': ('SoundBank Manager|Editors|SoundBank Editor|Free Space|Missing Files|Memory Size|'
                       'Decoded Size|Prefetch Size|File Size|On Disk|In User-Defined|Date Updated|Sample Rate|Format'),
    'TransportView': ('Soundcaster|Transport Control|No Object|Clear Soundcaster|Reset All States|Reset All Switches|'
                      'Play Originals|Play Converted|Only Play Objects Included in Platform|'
                      'Cannot play during profile-only connection|Property|Reset Attenuation Preview'),
    'VirtualAcousticsView': 'Acoustic Texture Editor|Editors',
    'Views_Common_RTPC': 'Y Axis|X Axis|Mode|Notes|Y Axis Select|X Axis Select|Inspect|Color',
    'WwiseUI': 'Name|Value|No {0}|Text Filter|Object Filter|Notes|Edit...|Modified|Sources|Current Value|Inclusion',
    'GUIService': 'Click an object in Project Explorer.',
}
SHARED_UI={'WwiseUI','Views_Common_RTPC','GUIService'}

# These view captions are used verbatim to locate pre-registered Show... commands.
# Replacing them draws the raw command name over the shortcut column.
COMMAND_CAPTIONS={'Multi Editor','Property Editor','Source Editor','Voice Inspector',
                  'Contextual Help','Reference View','Batch Rename','Details','List View',
                  'Paste Properties','Schematic View'}
# Wwise also writes these strings to .wsettings as narrow property names.
# Chinese text there can serialize to XML control characters.
SETTINGS_KEYS={'Mixing Desk','Audio','Events','SoundBanks','Game Syncs','ShareSets','Sessions','Queries',
               'Show All Switches','Show All States','Show All RTPC','Show All Triggers'}


ADDED={
    'AudioFileImporter': ('Create new objects|Replace audio files|Localize languages|Match all|Perfect matches only|'
        'Select a folder to import your audio files|Select Folders to Import|Add Files...|Add Folders...|'
        'Import Tab Delimited...|Remove Selected|Remove All|None|Audio File/Folder|Select Template|'
        'Property Template|Object Type/Action|Object|Message Severity|Message|File Size|Date Modified|'
        'No object|Use existing object|Copy template|Browse...|Found matching object at destination.|'
        'No matching template found.'),
    'MediaPool': ('Utilities|Name|Database|Score|Waveform|Confirm Database Deletion|Databases|Filters|Loop|'
        'Settings|Auto-Play on Selection|Auto-select detected regions|Add Files to Audio File Importer|'
        'Add Regions to Audio File Importer|Find Similar (Region)|Deselect All Regions|Deselect Region|'
        'Select All File Markers Regions|Select All Detected Regions|Searching for results...|Metadata Field|'
        'Value|Selected Fields|Audio Description|Databases / Filters|Stop Search|Refresh Search|'
        'Create new filter|Add Field as Column|Add Field as Filter'),
    'PropView': ('Sources|Browse target...|Add Action|Remove Action|RTPC List|RTPC Editor|Sidechain Mix|'
        'Browse to Include a Target|Browse to Exclude a Target|Group Selection|Add Empty Group|Add All Children|'
        'Add objects to the Random Container. Drag them here.|Add All Children to Playlist|Add Child to Playlist|'
        'Add Stinger|Remove Stinger|Create Transition Group|Display Categories as Text|Display Categories as Icons|'
        'Use Vertical Fader for Volume|Use Horizontal Slider for Volume|Use Vertical Fader for Make-Up Gain|'
        'Use Horizontal Slider for Make-Up Gain'),
    'GameProfiler': ('Replay Position|Start Position|Loop Position|Restart Replay Automatically|'
        'Use Random Choices from Profile Session|Sync Profiler with Replay|Play Captured Audio|Simulate API Calls|'
        'Set Start Position Here|Set Loop Position Here|Profiler Audio|Error: Could not export audio|Acoustics|'
        'Bus/Voice|Receive|Load Capture Session|Sidechain Mix'),
    'GameProfiler3D': ('Game Units Per Meter|Acoustics|Gain Start (dB)|Gain Target (dB)|Follow Scene Object|'
        'Selection Properties|Scene Graph|Scene Graph Filter|Enable Scene Graph Filters|Add to Scene Graph Filters|'
        'Hide Selected in 3D Viewer|Show Only Selected in 3D Viewer|Show All in 3D Viewer|Property|Reference'),
    'MiscView':'Busses Console|Bus Input|Bus Output',
    'MusicView':'Fade Editor|Segment Editor|Transition Viewer',
    'Views_Common_RTPC':'Add RTPC|Mute|Solo|Change RTPC Game Parameter (X axis)',
    'WwiseUI':'No results for the current search.|All',
}
REMOVED={
    'GameProfiler3D':{'Spatial Audio Object View','Game Object 3D Viewer Options'},
    'MiscView':{'Master-Mixer Console'},
    'MusicView':{'Music Fade Editor','Music Segment Editor'},
    'PropView':{'Target Bus','Fade Out','Fade In','Curve','Target Property','No results for the current search.','All'},
}


def view_captions(version):
    # Keep the two versions independent even if they run in the same process.
    result = dict(VIEW_CAPTIONS)
    if version.startswith('2026.'):
        del result['Replay']
        for module, removed in REMOVED.items():
            result[module] = '|'.join(s for s in result[module].split('|') if s not in removed)
        for module, extra in ADDED.items():
            values = (result.get(module, '') + '|' + extra).strip('|').split('|')
            result[module] = '|'.join(dict.fromkeys(values))
    return result


def view_path(module):
    return (BIN if module in SHARED_UI else BIN / 'Views') / (module + '.dll')


def caption_data(buf):
    header=struct.unpack_from('<I',buf,60)[0]
    if buf[header:header+6]!=b'PE\0\0\x64\x86': raise ValueError('Expected a Windows x64 view')
    table=header+24+struct.unpack_from('<H',buf,header+20)[0]
    for i in range(struct.unpack_from('<H',buf,header+6)[0]):
        name,vs,va,n,ptr,flags=struct.unpack_from('<8sIIII12xI',buf,table+i*40)
        if name.rstrip(b'\0')==b'.rdata' and flags==0x40000040 and ptr+n<=len(buf):
            return ptr,ptr+min(n,vs)
    raise ValueError('Missing read-only data section')

def localize_views(src,dest,version,stats,words):
    labels=set()
    for module,line in view_captions(version).items():
        rel=view_path(module)
        path=target_file(dest, rel)
        base=path.read_bytes()
        a,z=caption_data(base)
        original=(src/rel).read_bytes()
        start,stop=caption_data(original)
        if original[start:stop]!=base[a:z]: raise RuntimeError('Unexpected view data: '+module)
        out=bytearray(base)
        for en in line.split('|'):
            zh=words.lookup(en,'views')
            if not zh: continue
            if en.endswith('...') and not zh.endswith(('…','...')):zh+='...'
            if en in COMMAND_CAPTIONS|SETTINGS_KEYS or (module!='TransportView' and any((ord(ch)&127)==0 for ch in zh)):
                continue
            old,new=en.encode('utf-16le'),zh.encode('utf-16le')
            if len(new)>len(old) or not zh or '\0' in zh or not same_fields(en,zh):
                continue
            # Require a complete, aligned, null-delimited label. Preserve its storage size.
            matches=[a+hit.start()+2 for hit in re.finditer(re.escape(b'\0\0'+old+b'\0\0'),base[a:z])
                     if hit.start()%2==0]
            expected=2 if version.startswith('2024.') and (module,en)==('TransportView','Soundcaster') else 1
            if len(matches)!=expected: raise RuntimeError((module,en,matches))
            if (module,en)==('TransportView','Soundcaster'):
                # The other copy prefixes the four Show All ... settings in Wwise.wsettings.
                suffix=('\0Shift+S\0').encode('utf-16le')
                matches=[i for i in matches if base.startswith(suffix,i+len(old))]
                if len(matches)!=1:raise RuntimeError('Missing Soundcaster display caption')
            for pos in matches:
                out[pos:pos+len(old)]=new.ljust(len(old),b'\0')
                stats['view_captions']+=1
                words.hit(en,'views')
            labels.add(en)
        if module=='PropView':
            token='Search\tSearchInPropertyEditor'
            marker=('\0'+token+'\0').encode('utf-16le')
            if base.count(marker,a,z)!=1:raise RuntimeError('Unknown search control')
            pos=base.index(marker,a,z)+2
            value=convert_label(token,words,True,'views')
            if value.partition('\t')[2]!=token.partition('\t')[2] or len(value)>len(token):
                raise RuntimeError('Property search command changed')
            if value!=token:
                out[pos:pos+len(token)*2]=value.encode('utf-16le').ljust(len(token)*2,b'\0')
                stats['view_captions']+=1
                labels.add('Search')
        if len(base)!=len(out) or base[:a]!=out[:a] or base[z:]!=out[z:]:
            raise RuntimeError('Unexpected view changes: '+module)
        if out!=base:
            path.write_bytes(out)
            stats['view_modules']+=1
        if path.read_bytes()!=out: raise RuntimeError('Cannot verify view: '+module)
    stats['view_labels']=len(labels)

def dynamic_menus(src,dest,version,stats,words):
    rel=BIN/'WwiselibUI.dll'
    path=target_file(dest, rel)
    base=path.read_bytes()
    original=(src/rel).read_bytes()
    a,z=caption_data(base)
    start,stop=caption_data(original)
    if base[a:z]!=original[start:stop]:raise RuntimeError('Unexpected menu data')
    out=bytearray(base)
    formats = FORMATS + MORE_FORMATS if version.startswith('2026.') else FORMATS
    for label in formats:
        old=label.encode('utf-16le')
        marker=b'\0\0'+old+b'\0\0'
        if base.count(marker,a,z)!=1:raise RuntimeError('Unexpected menu label: '+label)
        pos=base.index(marker,a,z)+2
        new=convert_label(label,words,True,'dynamic')
        if new==label:continue
        if new.partition('\t')[2]!=label.partition('\t')[2] or pos%2:raise RuntimeError(label)
        encoded=new.encode('utf-16le')
        if len(encoded)>len(old):raise RuntimeError('Menu caption too long: '+label)
        out[pos:pos+len(old)]=encoded.ljust(len(old),b'\0')
        stats['dynamic_menu_items']+=1
    if len(out)!=len(base) or base[:a]!=out[:a] or base[z:]!=out[z:]:raise RuntimeError('Unexpected data')
    path.write_bytes(out)
    if path.read_bytes()!=out:raise RuntimeError('Menu verification failed')

def help_captions(raw):
    # Translate metadata labels only. Keep the default values, unit names and links intact.
    labels={'Default value':'默认值','Range':'取值范围','Units':'单位'}
    return re.sub(r'(?m)(^|<p>|<br/>)(Default value|Range|Units):[ ]*',
                  lambda m:m[1]+labels[m[2]]+'：',raw)


def ui_files(src):
    for name in (*CORE, 'Views_Common_*.dll', 'Views/*.dll', 'Plugins/Ak*.dll'):
        for file in sorted((src / BIN).glob(name)):
            yield file.relative_to(src)


def localize_resources(src, dest, rel, ui, stats):
    changes = {}
    for token, buf in resources(src / rel).items():
        typ, _, lang = token
        if lang not in (0, 1033, 2048, 4105):
            continue

        def translate(text):
            value = convert_label(text, ui, typ == 4)
            if value != text:
                stats['menu_items' if typ == 4 else 'dialog_labels'] += 1
                if text.partition('\t')[2] != value.partition('\t')[2]:
                    raise RuntimeError(f'Menu command changed: {rel} {token}')
            return value

        if Template(buf, lambda s: s).convert(typ) != buf:
            raise RuntimeError(f'Unknown resource format: {rel} {token}')
        translated = Template(buf, translate).convert(typ)
        if translated != buf:
            changes[token] = translated
    if changes:
        apply_resources(target_file(dest, rel), changes)
        stats['ui_files'] += 1


def localize_help(src, dest, version, stats):
    # Use only the matching built-in help pages present in this installation.
    for file in src.glob('**/zh/*.html'):
        rel = file.parent.parent.relative_to(src) / 'en' / file.name
        if not (dest / rel).is_file():
            continue
        raw = file.read_bytes().decode('utf-8')
        if not re.search('[一-鿿]', raw.split('</head>')[-1]):
            continue
        new = help_captions(raw)
        if new != raw:
            if re.findall('<[^>]*>', raw) != re.findall('<[^>]*>', new):
                raise RuntimeError(f'Help tags changed: {rel}')
            stats['help_metadata_pages'] += 1
        target_file(dest, rel).write_bytes(new.encode('utf-8'))
        stats['help_pages'] += 1

    if version.startswith('2026.'):
        for file in src.glob('Data/**/Md/zh/*.md'):
            rel = file.parent.parent.relative_to(src) / 'en' / file.name
            if not (dest / rel).is_file():
                continue
            data = file.read_bytes()
            if re.search('[一-鿿]', data.decode('utf-8-sig')):
                target_file(dest, rel).write_bytes(data)
                stats['markdown_help_pages'] += 1


def apply(source: Path, target: Path, version: str) -> dict:
    """Localize target/Authoring and return counts. Both paths are install roots."""
    if version not in EXE_HASHES:
        raise ValueError(f'不支持的 Wwise 版本。{version}')
    source = Path(source).resolve(strict=True)
    target = Path(target).resolve(strict=True)
    src = source / 'Authoring'
    dest = target / 'Authoring'
    if (target.is_relative_to(source) or source.is_relative_to(target)
            or src.resolve(strict=True) != src or dest.resolve(strict=True) != dest):
        raise ValueError('原版和副本必须是互相独立的安装目录。')
    if hashlib.sha256((src / BIN / 'Wwise.exe').read_bytes()).hexdigest() != EXE_HASHES[version]:
        raise RuntimeError(f'Wwise.exe 与已验证的英文原版 {version} 不匹配。')

    ui = Glossary(version)
    stats = Counter()
    modules = list(ui_files(src))
    required = {BIN / name for name in CORE} | {view_path(name) for name in view_captions(version)}
    xmls = [OBJECTS] + [file.relative_to(src) for file in (src / BIN / 'Plugins').glob('*.xml')]
    for rel in sorted(required.union(modules, xmls)):
        path = target_file(dest, rel)
        if path.read_bytes() != (src / rel).read_bytes():
            raise RuntimeError(f'副本与原版不符。{rel}')

    for rel in modules:
        localize_resources(src, dest, rel, ui, stats)
    localize_views(src, dest, version, stats, ui)
    dynamic_menus(src, dest, version, stats, ui)
    for rel in xmls:
        xml_file(src, dest, rel, ui, stats)
    localize_help(src, dest, version, stats)

    fields = ('menu_items', 'dialog_labels', 'view_captions', 'object_labels',
              'plugin_labels', 'dynamic_menu_items', 'extra_group_segments')
    if sum(ui.counts.values()) != sum(stats[name] for name in fields):
        raise RuntimeError('词典命中次数与实际替换数不一致。')
    expected = (242, 20, 1211) if version.startswith('2024.') else (353, 27, 1387)
    counts = (stats['view_captions'], stats['dynamic_menu_items'], stats['object_labels'])
    if counts != expected or not stats['menu_items'] or not stats['dialog_labels']:
        raise RuntimeError(f'关键界面翻译数不匹配。预期 {expected}，实际 {counts}')
    return dict(stats)
