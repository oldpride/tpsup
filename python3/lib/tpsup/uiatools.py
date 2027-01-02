import io
from pprint import pformat
import re
import sys
from time import sleep
import pywinauto
from pywinauto.application import Application, WindowSpecification
from pywinauto.controls.uiawrapper import UIAWrapper
import win32api
import win32con


from typing import Union
import tpsup.locatetools
from tpsup.logbasic import log_FileFuncLine
import tpsup.keyvaluetools
import tpsup.ocrtools
import threading

def dump_window(o: Union[WindowSpecification, UIAWrapper], app: Application = None) -> None:
    print(f"\ninput's python class name={type(o).__name__}")

    d = {
        'window': None,
        'wrapper': None,
    }
    
    if isinstance(o, WindowSpecification):
        d['window'] = o
        d['wrapper'] = o.wrapper_object()
    elif isinstance(o, UIAWrapper):
        d['wrapper'] = o
        window_handle = o.handle
        if app is not None:
            d['window'] = app.window(handle=window_handle)
        else:
            raise ValueError("app must be provided if o is a UIAWrapper")
    else:
        raise TypeError(f"Expected WindowSpecification or UIAWrapper, got {type(o)}")

    for k in ['window', 'wrapper']:
        x= d[k]
        print(f"{k}'s python class name={type(x).__name__}")

    print("\n")
    for k in ['window', 'wrapper']:
        x= d[k]
        # if window_text() method exists, print it
        if hasattr(x, "window_text"):
            if callable(x.window_text):
                print(f"{k}'s window_text={clean_text(x.window_text())}")
            else:
                print(f"{k}'s window_text is not callable")
        else:
            print(f"{k}'s window_text does not exist")

    for k in ['window', 'wrapper']:
        x= d[k]
        # to lookup wrapper, we have to explicitly use wrapper
        print(f"\n{k}.__dict__ = {x.__dict__}\n")

    for k in ['window', 'wrapper']:
        x= d[k]
        print(f"\ndir({k}) = {dir(x)}")

    for k in ['window', 'wrapper']:
        x= d[k]
        if hasattr(x, 'print_control_identifiers' ):
            if callable(x.print_control_identifiers):
                print(f"\n{k}.print_control_identifiers()=")
                print(f"{x.print_control_identifiers()}")
            else:
                print(f"{k}.print_control_identifiers() is not callable")
        else:
            print(f"{k}.print_control_identifiers() does not exist")
    
    for k in ['window', 'wrapper']:
        x= d[k]
        print(f"\n{k}'s child windows")
        for w in x.children():
            print(f"{k}'s child window={w}, title={clean_text(w.window_text())}, python={type(w).__name__}, class_name={w.class_name()}")

class UiaEnv:
    locate: callable = None
    follow: callable = None
    explore: callable = None

    descendants: list = []  # list of dict with keys: window, title, control_type, class_name 
                            # of the current top window.

    def __init__(self, 
                 **opt):
        
        self.app: Application = opt.get('app', None)
        self.desktop = opt.get('desktop', None)
        self.title_re: str = opt.get('title_re', None)
        self.title: str = opt.get('title', None)
        self.window_and_child_specs = []
        self.current_window: WindowSpecification = None # a sub-window of the top_window
        self.top_window: WindowSpecification = None # top window of the connected app

        # self.init_steps = opt.get('init_steps', [])
        
        # # one of these must be provided: app, title_re
        # if not (self.app or self.title_re):
        #     raise ValueError("Either app or title_re must be provided")
        
        self.backend = 'uia'

        if not self.app:
            self.app = Application(
                # backend="win32", # win32 is the default.
                # backend="uia", # uia is modern and preferred.
                backend=self.backend,
            )

        if not self.desktop:
            self.desktop = pywinauto.Desktop(backend=self.backend)
        
        locateEnv = tpsup.locatetools.LocateEnv(
            locate_cmd_arg=self.locate_cmd_arg,
            locate_dict=self.locate_dict,
            locate_usage_by_cmd=self.locate_usage_by_cmd,
            **opt)
        self.locate = locateEnv.locate
        self.follow = locateEnv.follow
        self.explore = locateEnv.explore

        self.outline = False  # outline mode off by default.

    locate_usage_by_cmd = {
        'backend': {
            'usage': """
                get or set the backend to win32 or uia. default is uia.
                examples:
                backend     # get the current backend
                backend=uia
                backend=win32

                changing backend will
                - trigger 'app' and 'desktop' to use the new backend.
                - not trigger re-connect, use 'connect' command to re-connect.
            """,
        },
        'child': {
            'short': 'c',
            'need_arg': True,
            'usage': """
                child=index
                child=spec
                locate a child index from the descendants list or a spec.
                this makes the located child the current window, but not click it.
                examples:
                    c=13
                    c=title="Untitled - Notepad" control_type="Edit"
                """,
        },
        'child2': {
            'short': 'c2',
            'need_arg': True,
            'usage': """
                legacy version of child command, following after descendants2 command.
            """,
        },
        'click': {
            'short': 'cl',
            'no_arg': True,
            'usage': """
                click the the current window.
                examples:
                click
            """,
        },
        'control_identifiers': {
            'short': 'ci',
            'no_arg': True,
            'usage': """
                get the control identifiers of the current window
                ci
            """,
        },
        'connect': {
            'short': 'conn',
            'need_arg': True,
            'has_dryrun': True,
            'usage': """
                connect with title_re, title, pid, auto_id, class, type
                examples:
                optionally run 'desktop' command to list top windows first.
                conn=title_re=.*tianjunk.* 
                conn=re=.*tianjunk.*   # same as above
                conn=title="tianjunk - Notepad"
                conn=title_re=.*/Users/tian # for cygwin mintty
                conn=pid=1234  # process id of the top window
                    note: some processes may not have a top window, you would get 
                        RuntimeError: No windows for that process could be found
                conn=auto_id=2 # automation_id
                conn=class=Notepad # class_name
                conn=type=Window # control_type
                
                
                """,
        },
        'current': {
            'no_arg': True,
            'usage': """
                print the current window spec.
                current
            """,
        },
        'descendants': {
            'short': 'desc',
            'has_dryrun': 1,
            'usage': """
                list all descendant windows of the current window. 
                showing parent-child relationship using indentation.
                some children will only show after you click parent.
                attributes:
                    depth:     max depth of children, default 5
                    count:     max number of descendants to list, default 100
                    timeout:      default 2s
                example:
                    desktop
                    conn=title="Program Manager"

                    desc             # default depth=5
                    desc=depth=1     # only the children of top window
                    desc=timeout=2
                to list descendants of top window, use 'top' command to switch 
                    current window to top window first.
            """,
        },
        'descendants2': {
            'short': 'desc2',
            'has_dryrun': 1,
            'usage': """
                legacy version of descendants command by extracting from self.window_and_child_specs
                from control_identifiers() output.
            """,
        },
        'desktop': {
            'short': 'desk',
            'usage': """
                list all top windows of the desktop.
                'connect' command can be used to connect to one of the top windows.
                examples:
                    desk         # list all top windows of the desktop
                    desk=title_re=.*notepad.*  # list all top windows with title matching the title_re
                    desk=re=.*notepad.*  # same as above
                    desk=title="Program Manager"
                    desk=class=Shell_TrayWnd # class name of Windows taskbar
                    desk=pid=1234  # process id of the top window
                note:
                    in win32 mode, 
                    - you will see more top windows, including some system windows.
                    - control_type, automation_id are often not available.
                    - is_visible and is_enabled are often false.
            """,
        },
        'find': {
            'need_arg': 1,
            'has_dryrun': 1,
            'usage': """
                search for windows matching the criteria.
                similar to unix 'find' command.
                    find=criterias

                criterias are key=value pairs separated by space.
                    action=<action>
                    auto_id=<automation_id>
                    class=<class_name>
                    pid=<process_id>
                    scope=<scope> 
                    title=<title>
                    title_re=<title_re>  
                    type=<control_type>

                    # search setting
                    timeout=<seconds>
            
                2nd level criterias
                    action2=<action>
                    auto_id2=<automation_id>
                    class2=<class_name>
                    scope2=<scope> 
                    title2=<title>
                    title_re2=<title_re>  
                    type2=<control_type>

                2nd level criteria is needed when, 
                    for example, we want to close a error popup.
                        find=title="Close" control_type="Button"
                    but this critera is too broad, because there may be many buttons with title="Close".
                    therefore, we need to narrow down with
                        find=title_re=".*PuTTY.*Error.*" scope=desktop  action=click timeout=3 title2="OK" action2=click
                action can be multiple:
                    click         - click the find results
                    move=position - move the find results to position
                    type          - type text into the find results

                class/class2
                    the class_name to match, eg, Notepad, Edit, etc.

                pid
                    the process_id of the window to match

                scope can be:
                    desktop  - search all desktop windows
                    top      - search only the top window and its children of the connected app, this is the default scope.
                    current  - search only the current window and its children of the connected app
                scope2 can be:
                    child - search the child windows of the matched level 1 windows.
                            somehow I always got empty list.
                    all   - search the matched level 1 windows' top-window's descendants.
                            basically adding siblings, uncles, cousins, etc, in addition to children.
                            this is the default.

                timeout
                    the maximum time to search for each top-level window.
                    default is 5 seconds.

                title_re/title2 can be:
                    .*      - match any title
                    notepad - match title containing 'notepad'

                title/title2 
                    the exact title to match.

                type/type2
                    is the control_type to match, eg, Window, Button, Edit, Text, etc.

                examples:
                    find=title_re=.*tianjunk.*
                    find=scope=desktop title_re=.*notepad.* type=Window
                    find=scope=top title_re=.*notepad.* type=Button action=click
                    find=scope=current title_re=.*notepad.* type=Edit action=type=hello{ENTER}

                    the following is to close putty error popup windows:
                        - to create the error popup, run putty to connect to a non-existing host
                        backend=win32   # the move command only works with win32 backend
                        find=title_re=".*PuTTY.*Error.*" scope=desktop action action=move=topleft timeout=3 title2="OK" action2=click
                if search scope was desktop, you can use 'connect=title=...' to connect to the matched top window.       
            """,
        },      
        'move': {
            'need_arg': True,
            'has_dryrun': 1,
            'short': 'mv',
            'usage': """
                this only works after command backend=win32.
                you may need to 'click' the current window first to bring it to front.

                move the current window to (x,y) position.
                'center' or 'c' - move to center of screen
                'topleft' or 'tl' - move to top left corner of screen
                'topright' or 'tr' - move to top right corner of screen
                'bottomleft' or 'bl' - move to bottom left corner of screen
                'bottomright' or 'br' - move to bottom right corner of screen

                examples:
                    move=center
                    move=tl
                    move=100,200
                """,
        }, 
        'outline': {
            'usage': """
                outline      # show current outline status
                outline=yes  # or true, 1, to turn on outline
                outline=no   # or false, 0, to turn off outline
                draw an outline of the current window.
                """,
        },

        'start': {
            'need_arg': True,
            'usage': """
                start=notepad.exe
                start="C:\\Program Files\\Mozilla Firefox\\firefox.exe"
                start="C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe"
                s="C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe"
                """,
        },
        'texts': {
            'usage': """
                get the texts of the current window.
                if variable is given, store the texts in the list, a global var.
                texts
                texts=varname
            examples:
                texts
                texts=txt_list                
            """,
        },
        'title': {
            'siblings': ['title_re'],
            'usage': """
                set or get title or title_re.
                    - set: set the title or title_re for the next 'start' command.
                    - get: get the current value of title or title_re.
                    - unset: set title or title_re to None
                note: 'connect' has a arg for title or title_re, different from this command.
                examples:
                    title="notepad - Notepad"
                    title_re=.*notepad.*
                    title
                    title_re
                    title=unset
                    title_re=unset

            """,
        },
        'top' : {
            'usage': """
                top           # switch current window to top window.
                top=<index>   # switch current window to the top window by index from 'desktop' command.

                note: 
                    - only pywinauto.Application has top_window().
                    - pywinauto.Desktop doesn't have top_window().
                    - desktop has top windows which we can connect to.
            """,
        },
        'type': {
            'short': 'ty',
            'need_arg': 1,
            'usage': """
                type keyboard keys into the current window.
                ty=hello
                ty="hello world{ENTER}"
                typ="hello{SPACE}world{ENTER}"   # sometimespace needs to be explicit
                ty={UP}
                ty={F5}
            """,
        },
        'ocr': {
            'need_arg': True,
            'usage': """
                perform OCR on the current window.
                ocr=print       # print OCR text
                ocr=re=<regex>  # search OCR text
                ocr=wait_re=<regex>  # wait until regex appears
                ocr=timeout=<seconds>
                ocr=interval=<seconds>
            """,
        },

    }

    def get_windowspec_from_uiawrapper(self, u: UIAWrapper) -> WindowSpecification:
        """
        get the WindowSpecification from a UIAWrapper.
        """
        handle = u.handle
        w:WindowSpecification = self.app.window(handle=handle)
        return w

    def get_control_identifiers(self, o: Union[WindowSpecification, UIAWrapper]) -> str:
        """
        return the control identifiers as a string.
        by default, print_control_identifiers prints to stdout.
        """
        # Create a StringIO object to capture the output
        old_stdout = sys.stdout
        redirected_output = io.StringIO()
        sys.stdout = redirected_output

        if isinstance(o, UIAWrapper):
            w = self.get_windowspec_from_uiawrapper(o)
        else:
            w = o

        try:
            # Call print_control_identifiers()
            w.print_control_identifiers()
        finally:
            # Restore standard output
            sys.stdout = old_stdout

        # Get the captured output as a string
        control_identifiers_string = redirected_output.getvalue()

        return control_identifiers_string


    def find_process_one_window(self, w1: WindowSpecification, 
                              mc1: dict, # match criteria
                              search_top_window: WindowSpecification,
                              level2_dict: dict, # level 2 match criteria
                              **opt) -> int: # return number of matches
        """
        process a window in search mode, according to 
        """
        debug = opt.get('debug', False)
        indent = opt.get('indent', '')  
        w1_spec = self.get_window_spec(w1)
        if debug:
            print(f"checking window: w1={w1_spec}")
        if not window_matches_criteria(w1, mc1, debug=debug):
            return 0

        # if we reach here, we have a match. always print it with top window info
        print()
        if level2_dict:
            print(f"---------------- level 1 match ----------------")
        print(f"{indent}under top window={self.get_window_spec(search_top_window, format='str', indent=indent)}")
        print(f"{indent}  matched window={self.get_window_spec(w1, format='str', indent=indent)}")

        if actions := mc1.get('actions', None):
            for action in actions:
                if action == 'click':
                    print(f"{indent}    clicking window.")
                    self.click_window(w1, **opt)
                elif action.startswith('move='):
                    position = action[5:]
                    print(f"{indent}    moving window to position={position}")
                    self.move(w1, position, **opt)
                elif action.startswith('type='):
                    to_type = action[5:]
                    print(f"{indent}    typing '{to_type}' into window.")
                    w1.type_keys(to_type, with_spaces=True, set_foreground=True)
                    sleep(1)
                else:
                    raise ValueError(f"unknown search action={action} in criteria={mc1}")

        if level2_dict:
            scope2 = level2_dict['scope2']
            mc2 = level2_dict['criteria_dict2']
            if scope2 == 'child':
                if debug:
                    print(f"w1.descendants()={pformat(w1.descendants())}")
                    print(f"w1.children()={pformat(w1.children())}")
                search_windows = w1.descendants()
            elif scope2 == 'all':
                if debug:
                    print(f"search_top_window.descendants()={pformat(search_top_window.descendants())}")
                search_windows = search_top_window.descendants()
            else:
                raise ValueError(f"unknown scope2={scope2}")
            
            print(f"\n    searching level 2 windows in scope2={scope2} with criteria={mc2}")
            
            match_count = 0
            for w2 in search_windows:
                if debug:
                    print(f"w2 = {self.get_window_spec(w2)}")
                # recursively search level 2 windows
                match_count += self.find_process_one_window(w2, mc2, search_top_window, None, indent='    ', **opt)
            
            # if we have level 2 criteria, 'action' has been already processed in 
            # above recursive calls.
            return match_count 
        else:
            match_count = 1        
        return match_count

    def click_window(self, w: WindowSpecification, **opt) -> bool:
        try:
            w.click_input()
            sleep(1)
        except pywinauto.timings.TimeoutError as e:
            print(f"TimeoutError: child spec didn't appear in time.")
            return False
        except pywinauto.findwindows.ElementNotFoundError as e:
            print(f"ElementNotFoundError: child spec is not valid, either closed or you need to wait longer.")
            return False
        return True

    def locate_cmd_arg(self, long_cmd: str, arg: str, **opt):
        debug = opt.get('debug', False)
        verbose = opt.get('verbose', 0)
        dryrun = opt.get('dryrun', False)
        
        ret = tpsup.locatetools.ret0.copy()

        if long_cmd == 'backend':
            if not arg in (None, 'win32', 'uia'):
                raise ValueError(f"backend must be win32 or uia, got {arg}")
            if dryrun:
                # syntax check is done now.
                return ret
            if arg is None:
                print(f"current backend is {self.backend}")
            else:
                if arg == self.backend:
                    print(f"backend is already {self.backend}, no change.")
                else:
                    print(f"changing backend from {self.backend} to {arg}")
                    self.backend = arg
                    self.app = Application(backend=self.backend)
                    self.desktop = pywinauto.Desktop(backend=self.backend)
                    self.top_window = None
                    self.current_window = None
                    self.window_and_child_specs = []
                    print(f"'app', 'desktop' will be re-initialized with the new backend.")
                    # note: changing backend will not trigger re-connect, use 'connect' command to re
        elif long_cmd == 'child':
            """
                child=<index>       # if integer, switch current_window to the 'descendants' index.
                child=top           # switch current_window to top_window
                child=child_spec    # switch current_window to top_window's child window matching child_spec.
            """

            if self.top_window is None:
                print("ERROR: top_window is None, cannot locate")
                print("       use desktop and top/connect command first to connect to an app's top window.")
                ret['bad_input'] = True
                return ret
            
            # if arg is integer, switch to that index in window_and_child_specs
            if arg.isdigit():
                idx = int(arg)

                if self.descendants is None:
                    print("ERROR: descendants is None, please run 'descendants' command first.")
                    ret['bad_input'] = True
                    return ret
                # max_child_specs = len(self.window_and_child_specs)
                num_descendants = len(self.descendants)
                if idx < 0 or idx >= num_descendants:
                    print(f"invalid idx {idx}, must be between 0 and {num_descendants-1}")
                    ret['bad_input'] = True
                else:
                    self.current_window = self.descendants[idx]['window']
                    if self.outline:
                        self.current_window.draw_outline(colour='red')
                    self.descendants = None  # clear descendants because current_window is changed.
                    print(f"switched current_window to child {idx}: {self.get_window_spec(self.current_window, format='str')}")

            elif arg.lower() == 'top':
                self.current_window = self.top_window
                if self.outline:
                    self.current_window.draw_outline(colour='red')
                self.descendants = None  # clear descendants because current_window is changed.
                print(f"switched current_window to top_window: {self.get_window_spec(self.current_window, format='str')}")
            else:
                """
                child_spec is a string like 
                    title="OK" control_type="Button", 
                    title_re=.*Notepad.*
                    title="Untitled - Notepad" control_type=Edit
                
                keys can be:
                    title
                    title_re
                    control_type
                    class_name
                    pid
                    auto_id

                quotes around title value are optional.

                we need to parse the string into a dict.
                """
                parts = tpsup.keyvaluetools.parse_keyvalue(arg)

                criteria_dict1 = {}
                for p in parts:
                    k = p['key']
                    v = p['value']
                    original = p['original']

                    # remove ", " if it is in the front of key
                    # eg, in title=OK, control_type=Button
                    k = re.sub(r',\s*', '', k)

                    if k not in ['title', 'title_re', 'control_type', 'class_name']:
                        raise ValueError(f"invalid child_spec key={k} in {original}, must be one of title, title_re, control_type, class_name")
                    # remove quotes if any
                    if (v.startswith('"') and v.endswith('"')) or \
                        (v.startswith("'") and v.endswith("'")):
                        v = v[1:-1]
                    elif (v.startswith('"') and not v.endswith('"')) or \
                            (v.startswith("'") and not v.endswith("'")):
                        raise ValueError(f"unmatched quote in {k}={v}")
                    criteria_dict1[k.strip()] = v.strip()
                print(f"parsed child_spec = {criteria_dict1}")
                # syntax check is done at this point.
                if dryrun:
                    return ret

                self.current_window = self.top_window.child_window(**criteria_dict1)
                if self.outline:
                    self.current_window.draw_outline(colour='red')
                # if not self.click_window(self.current_window, **opt):
                #     self.current_window = None
                #     self.descendants = None  # clear descendants because current_window is gone or changed.
                #     print(f"failed to locate child_spec {criteria_dict1} from {k}")
        elif long_cmd == 'child2':
            """
            legacy version of child command, following after descendants2 command.
            """
            if self.descendants2 is None:
                print("Error: you need to run 'descendants2' command first")
                ret['success'] = False
            else:
                idx = int(arg)
                # max_child_specs = len(self.window_and_child_specs)
                num_descendants2 = len(self.descendants2)
                if idx < 0 or idx >= num_descendants2:
                    print(f"invalid idx {idx}, must be between 0 and {num_descendants2-1}")
                    ret['bad_input'] = True
                    ret['success'] = False
                else:
                    criteria_dict = self.descendants2[idx]
                    print(f"set current_window to current_window's child {idx}: {criteria_dict}")
                    # extract args from child_window(...)

                    code = f"self.current_window.{criteria_dict}"
                    print(f"code={code}")
                    self.current_window = eval(code, globals(), locals())
                    if self.outline:
                        self.current_window.draw_outline(colour='red')
                    self.descendants2 = None  # clear descendants2 because current_window is changed.
                    print(f"use 'click' command to click the current_window.")
                    print(f"use 'desc2' command to list the descendants2 of the current_window.")
        elif long_cmd == 'click':
            if self.current_window is None:
                print("current_window is None, cannot click")
                ret['bad_input'] = True
            else:
                if not self.click_window(self.current_window, **opt):
                    self.current_window = None
                    self.descendants = []  # clear descendants because current_window is gone or changed.
        elif long_cmd == 'connect':
            """
            connect with title_re, title
            conn=title_re=.*tianjunk.*
            conn=re=.*tianjunk.*    # same as above
            conn=title="tianjunk - Notepad"
            conn=class=Notepad
            conn=pid=1234  # process id of the top window
            conn=auto_id=2 # automation_id
            """
            kv_pairs = tpsup.keyvaluetools.parse_keyvalue(arg)
            conn_param_dict = {}
            for kv in kv_pairs:
                k = kv['key']
                v = kv['value']
                original = kv['original']
                if k == 'auto_id':
                    conn_param_dict['automation_id'] = v
                elif k == 'class_name' or k == 'class':
                    conn_param_dict['class_name'] = v
                elif k == 'pid':
                    conn_param_dict['process'] = int(v)
                elif k == 'title_re' or k == 're':
                    if 'title' in conn_param_dict:
                        raise ValueError(f"cannot have both title and title_re in {original}")
                    conn_param_dict['title_re'] = v
                elif k == 'title':
                    if 'title_re' in conn_param_dict:
                        raise ValueError(f"cannot have both title and title_re in {original}")
                    conn_param_dict['title'] = v
                elif k == 'type' or k == 'control_type':
                    conn_param_dict['control_type'] = v              
                else:
                    raise ValueError(f"invalid connect key={k} in arg={original}")
                
            # at this point, syntax check is done.
            if dryrun:
                return ret
            
            print(f"connecting to window with {conn_param_dict}, backend={self.backend}")
            self.app = Application(backend=self.backend)
            print(f"app={pformat(self.app)}")
            result = self.app.connect(**conn_param_dict)
            print(f"after connected, result={result}")
            self.top_window = self.app.top_window()
            self.top_window.wait('visible')
            self.current_window = self.top_window
            if self.outline:
                self.current_window.draw_outline(colour='red')
            self.top_window.click_input()  # ensure the window is focused
            sleep(1)
            print(f"connected to window with {conn_param_dict}, top_window={self.top_window}")
            # self.refresh_window_specs()
        elif long_cmd == 'control_identifiers':
            if self.current_window is None:
                print("current_window is None, cannot get control identifiers")
                ret['bad_input'] = True
            else:
                try:
                    ci_string = self.get_control_identifiers(self.current_window)
                    print(f"current_window control identifiers:\n{ci_string}")
                except pywinauto.findwindows.ElementNotFoundError as e:
                    print(f"ElementNotFoundError: current_window is not valid, either closed or you need to wait longer.")
                    ret['bad_input'] = True
        elif long_cmd == 'current':
            """
            print the current state:
            top_window
            current_window
            """
            print(f"app.process={self.app.process}")

            if self.top_window is None:
                print("ERROR: top_window is None")
                print("       use desktop and top/connect command first to connect to an app's top window.")
                ret['bad_input'] = True
            else:
                print(f"top_window={self.get_window_spec(self.top_window)}")
                print(f"current_window={self.get_window_spec(self.current_window)}")
                print(f"top_window.process_id()={self.top_window.process_id() if self.top_window else None}")

        elif long_cmd == 'descendants':
            """
            attributes:
                    depth:     max depth of children, default 5
                    timeout:       default 2s
                    count:     max number of descendants to list, default 100
                example:
                    desc               # default depth=5 from current window
                    desc=depth=1       # only the children of top window
                    desc=timeout=2
            """
            # parse the attributes
            maxdepth=5
            maxcount=100
            timeout=2

            if arg:
                # prarse keyvalue
                kv_list = tpsup.keyvaluetools.parse_keyvalue(arg)
                for kv in kv_list:
                    k = kv['key']
                    v = kv['value']

                    if k == 'depth':
                        maxdepth = int(v)
                    elif k == 'timeout':
                        timeout = int(v)
                    elif k == 'count':
                        maxcount = int(v)
                    else:
                        raise ValueError(f"invalid descendants attribute {kv['original']}")

            if dryrun:
                # syntax check is done
                return ret

            if self.top_window is None:
                print("ERROR: top_window is None, cannot list descendants.")
                print("       use desktop and top/connect command first to connect to an app's top window.")
                ret['bad_input'] = True
            else:
                # we use self.* as global variables.
                self.descendants = []
                self.i = 0
                # start with top window and recursively print descendants
                def recursive_descendants(w: WindowSpecification, depth:int):
                    indent = '  ' * depth
                    print(f"{indent}{self.i} - {self.get_window_spec(w, format='str', indent=indent)}")
                    self.i += 1

                    if self.i >= maxcount:
                        print(f"(reached maxcount={maxcount}, stop listing more descendants.)")
                        return
                    
                    self.descendants.append(self.get_window_spec(w, format='dict'))

                    if depth >= maxdepth:
                        if w.children():
                            # only print if there are more children
                            print(f"{indent}(there are more children under but we reached maxdepth={maxdepth}.)")
                        return
                    for child in w.children():
                        recursive_descendants(child, depth=depth+1)

                recursive_descendants(self.current_window, depth=0)

                print(f"\nuse 'child=<index>' to locate a descendant window and set it as current_window.")
                print(f"use 'top' to switch current_window to top_window.")
                print(f"use 'click' to click the current_window.")
        elif long_cmd == 'descendants2':
            """
            legacy version of descendants command by extracting from self.window_and_child_specs
            from control_identifiers() output.
            """
            if self.current_window is None:
                print("current_window is None, cannot list descendants2")
                print("use 'desktop' + 'top' or 'connect' command first to connect to an app's top window.")
                ret['success'] = False
            else:
                self.descendants2 = self.get_ci_child_specs(self.current_window, debug=debug)
                # print the descendants2
                i = 0
                for s in self.descendants2:
                    print(f"{i} - {s}")
                    i += 1
            print(f"\nuse 'child2=<index>' to locate a descendant window and set it as current_window.")
                    
        elif long_cmd == 'desktop':
            """
            list all top windows of the desktop.
            'connect' command can be used to connect to one of the top windows.
            examples:
                desk         # list all top windows of the desktop
                desk=title_re=.*notepad.*  # list all top windows with title matching the title_re
                desk=title="Program Manager"
                desk=class=Shell_TrayWnd # class name of Windows taskbar
                desk=pid=1234  # process id of the top window
                desk=auto_id=some_id  # automation id of the top window
                desk=backend=win32  # list top windows using win32 backend
            """
            # parse arg for match criteria
            if arg:
                criteria_list = tpsup.keyvaluetools.parse_keyvalue(arg)
            else:
                criteria_list = []
            criteria_dict = {}

            for c in criteria_list:
                k = c['key']
                v = c['value']
                original = c['original']
                if k not in ['auto_id', 'class', 'pid', 'title', 'title_re', 're', 'type']:
                    raise ValueError(f"invalid desktop arg {original}, must be title_re=, title=, class=, pid=, auto_id=")

                if k == 'auto_id':
                    criteria_dict['automation_id'] = v                    
                elif k == 'class':
                    criteria_dict['class_name'] = v
                elif k == 'type':
                    criteria_dict['control_type'] = v
                elif k == 'pid':
                    try:
                        pid = int(v)
                        if pid <= 0:
                            raise ValueError
                    except ValueError:
                        raise ValueError(f"invalid pid={v} in {original}, must be a positive integer")
                    criteria_dict['process_id'] = pid
                elif k == 'title':
                    criteria_dict['title'] = v
                elif k == 'title_re' or k == 're':
                    if 'title' in criteria_dict:
                        raise ValueError(f"cannot have both title and title_re in {original}")
                    criteria_dict['title_re'] = v
                else:
                    raise ValueError(f"invalid desktop arg {original}, must be title_re=, title=, class=, pid=, auto_id=")
            
            print(f"listing all top windows of the desktop, match criteria={criteria_dict}")
            top_windows: list[pywinauto.WindowSpecification] = self.desktop.windows()
            self.top_windows_selector = []
            i = 0
            for w in top_windows:
                spec_dict = self.get_window_spec(w, format='dict')
                # apply match criteria
                if 'automation_id' in criteria_dict:
                    if criteria_dict['automation_id'].lower() != spec_dict['automation_id'].lower():
                        continue
                if 'class_name' in criteria_dict:
                    if criteria_dict['class_name'].lower() != spec_dict['class_name'].lower():
                        continue
                if 'control_type' in criteria_dict:
                    if criteria_dict['control_type'].lower() != spec_dict['control_type'].lower():
                        continue
                if 'process_id' in criteria_dict:
                    if int(criteria_dict['process_id']) != spec_dict['process_id']:
                        continue
                if 'title' in criteria_dict:
                    if criteria_dict['title'].lower() != spec_dict['title'].lower():
                        continue
                if 'title_re' in criteria_dict:
                    if not re.search(criteria_dict['title_re'], spec_dict['title'], re.IGNORECASE):
                        continue
                self.top_windows_selector.append(spec_dict)
                print(f"{i} - {self.get_window_spec(w, format='str')}")
                i += 1
            print(f"\nuse top=<index> or connect=title=... to connect to one of the top windows.")
        elif long_cmd == 'find':
            """
            find=criterias

            separator is space.
            """
            # parse arg into a dict
            criteria_list = tpsup.keyvaluetools.parse_keyvalue(arg)
            criteria_dict1 = {'actions': []}
            criteria_dict2 = {}

            scope1 = 'top' # default scope
            scope2 = None
            pid = None

            timeout = 5 # seconds

            for c in criteria_list:
                k = c['key']
                v = c['value']
                original = c['original']

                if k == 'action':
                    if v not in ['click'] and not re.match(r'(move|type)=.*', v):
                        raise ValueError(f"invalid {k}={v} in criteria={original}, must be one of click, move=, type=...")
                    criteria_dict1['actions'].append(v)
                elif k == 'action2':
                    if v not in ['click'] and not re.match(r'(move|type)=.*', v):
                        raise ValueError(f"invalid {k}={v} in criteria={original}, must be one of click, move=, type=...")
                    criteria_dict2.setdefault('actions', []).append(v)
                elif k == 'auto_id':
                    criteria_dict1['automation_id'] = v
                elif k == 'auto_id2':
                    criteria_dict2['automation_id'] = v
                elif k == 'class':
                    criteria_dict1['class_name'] = v
                elif k == 'class2':
                    criteria_dict2['class_name'] = v
                elif k == 'pid':
                    try:
                        pid = int(v)
                        if pid <= 0:
                            raise ValueError
                    except ValueError:
                        raise ValueError(f"invalid pid={v} in criteria={original}, must be a positive integer")
                    criteria_dict1['process_id'] = pid
                elif k == 'scope':
                    if v not in ['desktop', 'top', 'current']:
                        raise ValueError(f"invalid scope={v} in criteria={original}, must be one of desktop, top, current")
                    scope1 = v
                elif k == 'scope2':
                    if v not in ['child', 'all']:
                        raise ValueError(f"invalid scope2={v} in criteria={original}, must be one of child, all")                
                    scope2 = v
                elif k == 'timeout':
                    try:
                        to = int(v)
                        if to <= 0:
                            raise ValueError
                    except ValueError:
                        raise ValueError(f"invalid timeout={v} in criteria={original}, must be a positive integer")
                    timeout = to
                elif k == 'title_re':
                    if 'title' in criteria_dict1:
                        raise ValueError(f"cannot have both title and title_re in criteria={original}")
                    criteria_dict1['title_re'] = v
                elif k == 'title_re2':
                    if 'title' in criteria_dict2:
                        raise ValueError(f"cannot have both title2 and title_re2 in criteria={original}")
                    criteria_dict2['title_re'] = v
                elif k == 'title':
                    if 'title_re' in criteria_dict1:
                        raise ValueError(f"cannot have both title and title_re in criteria={original}")
                    criteria_dict1['title'] = v
                elif k == 'title2':
                    if 'title_re' in criteria_dict2:
                        raise ValueError(f"cannot have both title2 and title_re2 in criteria={original}")
                    criteria_dict2['title'] = v
                elif k == 'type':
                    criteria_dict1['control_type'] = v
                elif k == 'type2':
                    criteria_dict2['control_type'] = v
                else:
                    raise ValueError(f"invalid criteria key={k} in criteria={original}")
            
            if debug:
                print(f"parsed criteria_dict1={criteria_dict1},\n criteria_dict2={criteria_dict2}, scope={scope1}")

            has_level2_criteria = any(k != 'actions' for k in criteria_dict2)
            if (scope2 or criteria_dict2.get('actions')) and not has_level2_criteria:
                raise ValueError("scope2 or action2 is given, but no level 2 criteria is given.")
            if has_level2_criteria and not scope2:
                scope2 = 'all' # default scope2

            if scope1 != 'desktop' and pid is not None:
                raise ValueError(f"pid can only be used with scope=desktop, got scope={scope1}")

            if scope2:
                level2_dict = {
                    'scope2': scope2,
                    'criteria_dict2': criteria_dict2,
                }
            else:
                level2_dict = None
                
            # at this point, syntax check is done.
            if dryrun:
                return ret

            if scope1 == 'desktop':
                search_windows = self.desktop.windows()
            elif scope1 == 'top':
                if self.top_window is None:
                    print("ERROR: top_window is None, cannot search in 'top' scope")
                    print("       use desktop and top/connect command first to connect to an app's top window.")
                    ret['bad_input'] = True
                    return ret
                search_windows = [self.top_window]
            else:  # current
                if self.current_window is None:
                    print("current_window is None, cannot search in 'current' scope")
                    ret['bad_input'] = True
                    return ret
                search_windows = [self.current_window]

            print(f"searching windows in scope={scope1} with criteria={criteria_dict1}, level2_dict={level2_dict}")
            print(f"\n-------------- search results begin --------------")
            total_windows_searched = 0
            total_top_windows_searched = 0
            for w in search_windows:
                total_top_windows_searched += 1
                if scope1 in ['top', 'desktop']:
                    search_top_window = w
                else:
                    # scope == 'current'
                    search_top_window = self.top_window
                # # recursively search the window and its descendants
                # self.match_count = self.find_process_one_window(w, criteria_dict1, search_top_window, level2_dict, **opt)

                # def long_search():
                #     count = 0
                #     for dw in w.descendants():
                #         self.match_count += self.find_process_one_window(dw, criteria_dict1, search_top_window, level2_dict, **opt)
                #         count += 1
                #         if count %100 == 0 and debug:
                #             print(f"checked {count} descendant windows...")           

                # thread = threading.Thread(target=long_search)
                # thread.start()
                # thread.join(timeout=timeout)
                # if thread.is_alive():
                #     print(f"search timeout after {timeout}s, skipping children of window={self.get_window_spec(w)}")
                # run the whole search of this window in a daemon thread, so that a hung or
                # destroyed window (eg. a popup closed by our own click) can neither block
                # us forever nor keep the process alive at exit.
                subtotal_windows_searched = 0

                def search_one_top():
                    nonlocal subtotal_windows_searched, total_windows_searched
                    try:
                        subtotal_windows_searched += 1
                        total_windows_searched += 1
                        self.match_count = self.find_process_one_window(w, criteria_dict1, search_top_window, level2_dict, **opt)
                        count = 0
                        for dw in w.descendants():
                            try:
                                subtotal_windows_searched += 1
                                total_windows_searched += 1
                                self.match_count += self.find_process_one_window(dw, criteria_dict1, search_top_window, level2_dict, **opt)
                            except Exception as e:
                                # the window may have been destroyed by a previous click
                                if debug:
                                    print(f"skip descendant window due to {type(e).__name__}: {e}")
                            count += 1
                            if count % 100 == 0:
                                print(f"in top window title={clean_text(w.window_text())}, checked {count} descendant windows...")
                    except Exception as e:
                        if debug:
                            print(f"skip window due to {type(e).__name__}: {e}")

                self.match_count = 0
                thread = threading.Thread(target=search_one_top, daemon=True)
                thread.start()
                thread.join(timeout=timeout)
                if thread.is_alive():
                    print(f"search timeout after {timeout}s, skipping window title={clean_text(w.window_text())}")
                if verbose or debug:
                    print(f"thread top window title={clean_text(w.window_text())}, subtotal windows searched={subtotal_windows_searched}")


            print(f"-------------- search results end ----------------")
            print(f"total top windows searched={total_top_windows_searched}")
            print(f"total windows searched={total_windows_searched}")
            if self.match_count > 0:
                if scope1 == 'desktop':
                    print(f"scope1=desktop, use desktop+top or connect command to connect to the matched top window.")
        elif long_cmd == 'move':
            self.move(self.current_window, arg, **opt)

        elif long_cmd == 'ocr':
            if not hasattr(self, 'ocr_wait_timeout'):
                self.ocr_wait_timeout = tpsup.ocrtools.OCR_DEFAULTS['wait_timeout']
            if not hasattr(self, 'ocr_wait_interval'):
                self.ocr_wait_interval = tpsup.ocrtools.OCR_DEFAULTS['wait_interval']

            if arg == 'print':
                print(self.ocr(**opt))
            elif arg.startswith('re='):
                pattern = arg[len('re=')]
                opt['wait_pattern'] = pattern
                text = self.ocr(**opt)
                print(text)
                ret['success'] = bool(text)
            elif arg.startswith('wait_re='):
                pattern = arg[len('wait_re=')]
                opt['wait_pattern'] = pattern
                opt['wait_timeout'] = self.ocr_wait_timeout
                opt['wait_interval'] = self.ocr_wait_interval
                text = self.ocr(**opt)
                print(text)
                ret['success'] = bool(text)
            elif arg.startswith('timeout='):
                self.ocr_wait_timeout = float(arg[len('timeout='):])
            elif arg.startswith('interval='):
                self.ocr_wait_interval = float(arg[len('interval='):])
            else:
                raise ValueError(f"unknown ocr argument {arg}")
        elif long_cmd == 'outline':
            if arg is None:
                print(f"outline status={self.outline}")
            elif arg.lower() in ['yes', 'y', 'on', 'true', '1']:
                self.outline = True
            elif arg.lower() in ['no', 'n', 'off', 'false', '0']:
                self.outline = False
            else:
                print(f"invalid outline arg {arg}, must be one of yes/no, y/n, on/off, true/false, 1/0")
                ret['bad_input'] = True
        elif long_cmd == 'start':
            """
            when the start command spawns a new process for the window,
            app.top_window() may not work because it only works for the original process.
            we will have to connect to the window with title_re or title.
            but if title is not unique, we may connect to the wrong window.
            to mimimize this error, we try to connect to the new top window of the 
            desktop (note: desktop vs app).
            to find out the new window, we need to save the list of top windows
            before and after the start command.
            """

            # save the list of top windows of the desktop before starting the app
            desktop_top_windows_before: list[pywinauto.WindowSpecification] = self.desktop.windows()
            self.app.start(arg)
            print(f"started app with command: {arg}. sleeping for 2 seconds...")
            sleep(2) # wait for the app to start

            # save the list of top windows of the desktop after starting the app
            desktop_top_windows_after: list[pywinauto.WindowSpecification] = self.desktop.windows()
            """
            app.start("notepad.exe") 
            app.top_window()
            error:
                    in top_window
                    raise RuntimeError("No windows for that process could be found")

            likely due to notepad spawning a new process for the window. 
            therefore, if we try-catch this error, then we can use the following ways to
            connect to the window:
                1. use Desktop.windows() to find the new top window of the desktop
                2. use app.connect() to connect by title_re or title if given.
            """

            # reset top_window and current_window before calling 'start'
            self.top_window = None
            self.current_window = None

            print(f"after start, connecting to the new top window of the app's process.")
            # app.top_window() can take long time if the the new app spawn another process.
            # therefore, we set timeout here
            timeout = 5
            
            def slow_func():
                try:
                    self.top_window = self.app.top_window()
                except RuntimeError as e:
                    print(f"RuntimeError: {e}")
                    # if the error is "No windows for that process could be found"
                    if "No windows for that process could be found" in str(e):
                        print(f"seeing error 'No windows for that process could be found', likely due to app spawning a new process for the window.")
                        print(f"we will search for it in new windows of the desktop.")

            thread = threading.Thread(target=slow_func)
            thread.start()
            thread.join(timeout=timeout)
            if thread.is_alive():
                print(f"self.app.top_window() timeout after {timeout}s")
                self.top_window = None

            if self.top_window :
                print(f"after start, top_window={self.top_window}")
                self.current_window = self.top_window
                if self.outline:
                    self.current_window.draw_outline(colour='red')
                self.descendants = None  # clear descendants because current_window is changed.
                self.top_window.wait('visible')
                self.top_window.click_input()  # ensure the window is focused
                sleep(1)
                # self.refresh_window_specs()
            else:
                print(f"search for the new top window of the desktop.")
                # app.start() lost track of the child process.
                # we try to find the new top window of the desktop
                new_top_windows = []
                for w_after in desktop_top_windows_after:
                    if not any(w_after.handle == w_before.handle for w_before in desktop_top_windows_before):
                        new_top_windows.append(w_after)
                if len(new_top_windows) == 0:
                    print(f"no new top window found after running start command.")

                    # we don't set failure here, because we may run 'connect' later to connect to the window.
                    # ret['success'] = False
                    return ret
                print(f"new top windows found after running start command:")
                for w in new_top_windows:
                    print(f"    {w}, title={clean_text(w.window_text())}, {pformat(w)}")

                # filter new_top_windows with different criteria
                if self.title:
                    filtered_windows = [w for w in new_top_windows if w.window_text() == self.title]
                    if not filtered_windows:
                        print(f"no new top window found after running start command with title={self.title}")
                        return ret
                    else:
                        new_top_windows = filtered_windows 
                        # narrow down to filtered windows, prepare for next filter

                if self.title_re:
                    filtered_windows = [w for w in new_top_windows if re.search(self.title_re, w.window_text(), re.IGNORECASE)]
                    if not filtered_windows:
                        print(f"no new top window found after running start command with title_re={self.title_re}")
                        return ret
                    else:
                        new_top_windows = filtered_windows
                        # narrow down to filtered windows, prepare for next filter

                if len(new_top_windows) > 1:
                    print(f"multiple new top windows found after running start command, please refine title or title_re to narrow down:")
                    for w in new_top_windows:
                        print(f"    {self.get_window_spec(w, format='str')}")
                    return ret
                    
                self.current_window = self.top_window
                if self.outline:
                    self.current_window.draw_outline(colour='red')
                self.descendants = None  # clear descendants because current_window is changed.

                # AttributeError: 'UIAWrapper' object has no attribute 'wait'
                # self.top_window.wait('visible')
                if isinstance(self.top_window, UIAWrapper):
                    self.top_window = self.get_windowspec_from_uiawrapper(self.top_window)
                self.top_window.wait('visible')
                
                self.top_window.click_input()  # ensure the window is focused
                sleep(1)
        elif long_cmd == 'texts':
            """
            texts
            texts=list_var
            """
            # get the texts of the current window
            if self.current_window is None:
                print("current_window is None, cannot get texts") 
            else:
                try:
                    texts = self.current_window.texts()
                    print(f"current_window texts={texts}")

                    if arg:
                        print(f"cannot store texts (list) to global variable {arg}")
                        # store the texts in the global variable
                        globals()[arg] = texts
                except pywinauto.findwindows.ElementNotFoundError as e:
                    print(f"ElementNotFoundError: current_window is not valid, either closed or you need to wait longer.")
                    ret['bad_input'] = True
        elif long_cmd == 'title' or long_cmd == 'title_re':
            """
            title="notepad - Notepad"
            title_re=.*notepad.*
            title
            title_re
            title=unset
            title_re=unset

            set title or title_re for 'start' command to use.
            """
            if not arg:
                # get title or title_re
                if long_cmd == 'title':
                    print(f"self.title={self.title}")
                else:
                    print(f"self.title_re={self.title_re}")
            if arg:
                # set title or title_re
                v = arg
                # remove quotes if any
                if (v.startswith('"') and v.endswith('"')) or \
                   (v.startswith("'") and v.endswith("'")):
                    v = v[1:-1]
                elif (v.startswith('"') and not v.endswith('"')) or \
                     (v.startswith("'") and not v.endswith("'")):
                    raise ValueError(f"unmatched quote in {long_cmd}={v}")
                
                if v == 'unset':
                    v = None

                if long_cmd == 'title':
                    self.title = v
                    print(f"set title to {self.title}")
                else:
                    self.title_re = v
                    print(f"set title_re to {self.title_re}")
        elif long_cmd == 'top':
            """
            top
            top=<index>
            """
            if not arg:
                # set current_window to top_window
                if self.top_window is None:
                    print("ERROR: top_window is None")
                    print("       use desktop and top/connect command first to connect to an app's top window.")
                else:
                    self.current_window = self.top_window
                    if self.outline:
                        self.current_window.draw_outline(colour='red')
                    self.descendants = None  # clear descendants because current_window is changed.
                    print(f"set current_window to top_window")
                    print(f"use 'desc' + 'child' to explore descendants of current_window")
            else:
                # set current_window to the top window of the desktop with index arg
                if not self.top_windows_selector:
                    print("top_windows_selector is empty, please run 'desktop' command first")
                    ret['bad_input'] = True
                    ret['success'] = False
                else:
                    try:
                        idx = int(arg)
                    except ValueError:
                        print(f"invalid index {arg}, must be an integer")
                        ret['bad_input'] = True
                        ret['success'] = False
                        return ret
                    max_idx = len(self.top_windows_selector) - 1
                    if idx < 0 or idx > max_idx:
                        print(f"invalid index {idx}, must be between 0 and {max_idx}")
                        ret['bad_input'] = True
                        ret['success'] = False
                    else:
                        w = self.top_windows_selector[idx]['window']
                        title = self.top_windows_selector[idx]['title']
                        print(f"setting current_window and top_window to top window of the desktop with index {idx}, title={title}")
                        
                        # the following line causes error:
                        #     AttributeError: 'UIAWrapper' object has no attribute 'wait'
                        # self.current_window = w
                        # self.top_window = w
                        
                        # the following causes error:
                        #     Please use start or connect before trying anything else
                        # if isinstance(w, UIAWrapper):
                        #     w = self.get_windowspec_from_uiawrapper(w)
                        # self.current_window = w
                        # self.top_window = w

                        # we have to connect to the window because it is a separate process.
                        self.top_window = self.app.connect(handle=w.handle).window(handle=w.handle)
                        self.current_window = self.top_window
                        if self.outline:
                            self.current_window.draw_outline(colour='red')
                        self.descendants = None  # clear descendants because current_window is changed.

                        try:
                            self.current_window.click_input()  # ensure the window is focused
                            if self.outline:
                                self.current_window.draw_outline(colour='red')
                            sleep(1)
                            print(f"use 'desc' + 'child' to explore descendants of current_window")
                        except pywinauto.findwindows.ElementNotFoundError as e:
                            print(f"ElementNotFoundError: current_window is not valid, either closed or you need to wait longer.")
                            ret['bad_input'] = True
                            ret['success'] = False
        elif long_cmd == 'type':
            """
            type=string
            """
            # replace \n with {ENTER}
            arg = arg.replace('\n', '{ENTER}')
            self.current_window.type_keys(arg, with_spaces=True, pause=0.05)
        else:
            print(f"invalid long_cmd {long_cmd}")
            ret['bad_input'] = True
        
        return ret

    def locate_dict(self, locator: dict, **opt) -> dict:
        ret = tpsup.locatetools.ret0.copy()
        print("locate_ditct() is not implemented yet")
        return ret

    def get_window_spec(self, w: WindowSpecification, format:str = "dict", **opts) -> Union[dict, str]:
        """
        return the window spec as a dict.
        example:
            {
                'title': 'Untitled - Notepad',
                'control_type': 'Window',
                'class_name': 'Notepad',
                'title_re': '.*Notepad.*'
            }
        """

        debug = opts.get('debug', 0)
        full_title = clean_text(w.window_text())

        auto_id = None
        ct = None
        try:
            auto_id = w.element_info.automation_id
            ct = w.element_info.control_type
        except Exception as e:
            """
            when backend is win32, we may get exception here:
            Exception occurred: ('[WinError 87] The parameter is incorrect.process: %d', 4644)
            AccessDenied
            """
            if debug:
                print(f"Error getting element_info for window {full_title}: {e}")

        cn = w.class_name()
        pid = w.process_id()
        title_re = None
        is_enabled = w.is_enabled()
        is_visible = w.is_visible()

        # title_re is a shorter version of title, in particular, if title is too long.
        # when we come up with title_re, we try to remove escaped chars, quotes, ...
        short_titles = re.split(r'\t|\n|\r|\{|\}|\]|\[|\\r', full_title)
        debug and print(f"short_titles={short_titles}")

        # if short_titles length is 1, it means no \r in title.
        # if short_titles length > 1, it means there are \r in title.
        # in that case, we should pick the longest substring.
        if len(short_titles) > 1:
            debug and print(f"full_title={full_title}, short_titles={short_titles}")
            
            # method1. 
            # pick the longest substring
            longest_short_title = max(short_titles, key=len)
            debug and print(f"longest_short_title={longest_short_title}")
            
            longest_short_title = longest_short_title[:30] # truncate to at most 30 characters
            
            # replace the title part in child_spec
            title_re=f".*{longest_short_title}.*"
        else:
            # no \r in title
            if len(full_title) > 30:
                title_re = f".*{full_title[:30]}.*"
            else:
                title_re = full_title

        if format == 'dict':
            return {
                'auto_id': auto_id,
                'class_name': cn,
                'control_type': ct,
                'is_visible': is_visible,
                'pid': pid,
                'title': full_title,
                'title_re': title_re,
                'window': w,  # include the WindowSpecification object itself
            }
        elif format == 'str':
            """
            return the window spec as a string.
            example:
                title_re=".*Notepad.*", 
                title="Untitled - Notepad", control_type="Window", class_name="Notepad", auto_id="", pid=12345
            """
            indent = opts.get('indent', '')
            return f'title="{full_title}"\n{indent}    title_re="{title_re}" control_type={ct}\n{indent}    class_name={cn} auto_id={auto_id} pid={pid}\n{indent}    is_visible={is_visible} is_enabled={is_enabled}'
        else:
            raise ValueError(f"invalid format {format}, must be dict or str")

    def move(self, w: WindowSpecification, location, **opt):
        """
        move the current_window to the specified position.
        position can be:
            - 'center', 'c'
            - 'topleft', 'tl'
            - 'topright', 'tr'
            - 'bottomleft', 'bl'
            - 'bottomright', 'br' - move to bottom right corner of screen
            - 'x,y' where x and y are integers
        """
        dryrun = opt.get('dryrun', False)

        shortcuts = [
            'center', 'c',
            'topleft', 'tl',
            'topright', 'tr',
            'bottomleft', 'bl',
            'bottomright', 'br'
        ]
        if  re.search(r'^\d+,\d+$', location) or location.lower() not in shortcuts:
            raise ValueError(f"invalid move location {location}, must be either (x,y) or one of {shortcuts}")

        if dryrun:
            # syntax check is done.
            return
        
        # make sure we are using win32 backend for move
        if self.backend != 'win32':
            raise ValueError(f"move command only works with win32 backend, current backend is {self.backend}")
        
        self.screen_width = win32api.GetSystemMetrics(win32con.SM_CXSCREEN)
        self.screen_height = win32api.GetSystemMetrics(win32con.SM_CYSCREEN)
        rect = w.rectangle()
        width = rect.width()
        height = rect.height()
        if location.lower() in ['center', 'c']:
            new_x = int((self.screen_width - width) / 2)
            new_y = int((self.screen_height - height) / 2)
        elif location.lower() in ['topleft', 'tl']:
            new_x = 0
            new_y = 0
        elif location.lower() in ['topright', 'tr']:
            new_x = self.screen_width - width
            new_y = 0
        elif location.lower() in ['bottomleft', 'bl']:
            new_x = 0
            new_y = self.screen_height - height
        elif location.lower() in ['bottomright', 'br']:
            new_x = self.screen_width - width
            new_y = self.screen_height - height
        elif re.search(r'^\d+,\d+$', location):
            parts = location.split(',')
            new_x = int(parts[0])
            new_y = int(parts[1])
        else:
            raise ValueError(f"invalid move position {location}, must be one of {shortcuts}")
        
        print(f"moving window to {location} at ({new_x}, {new_y})")
        w.move_window(new_x, new_y)


    def get_ci_child_specs(self, w: WindowSpecification, **opts) -> list[str]:
        """
        get child specs from control_identifiers() output.
        return the list of child specs as strings.
        each child spec is like: child_window(title="Maximize", control_type="Button")
        """

        debug = opts.get('debug', False)
        use_original_spec = opts.get('use_original_spec', False)

        ci_string = self.get_control_identifiers(w)
        children = []
        multiline = ci_string
        # extract line like: child_window(title="\rhello\rworld\r", control_type="Document")
        # note this is a multi-line match because title can contain \r which is a line break.

        #    |    | child_window(title="Maximize", control_type="Button")

        while m := re.match(r".*?(child_window\(.+?\))", multiline, re.MULTILINE|re.DOTALL):
            child_spec = m.groups()[0]
            multiline = multiline[m.end():] # leftover string to be processed

            """
            example of child_spec:
                child_window(title="\rcurrent time=2025-08-23 02:40:46\r9:40 PM 8/22/2025", control_type="Document")
            challenges:
                - the child_spec's title can contain \r which is a line break.
                    we should pick a substring of title that doesn't contain \r.
                - there can be escaped quotes in the title.
                - also we should reduce the length of title to at most 30 characters.
            """

            if use_original_spec:
                children.append(child_spec)
                continue

            # now use_original_spec is False
            title_match = re.search(r'title="((?:[^"\\]|\\.)*)"', child_spec, re.DOTALL)
            if title_match:
                full_title = title_match.groups()[0]
                debug and print(f"full_title={full_title}")
                short_titles = re.split(r'\t|\n|\r|\{|\}|\]|\[|\\r', full_title)
                debug and print(f"short_titles={short_titles}")

                # if short_titles length is 1, it means no \r in title.
                # if short_titles length > 1, it means there are \r in title.
                # in that case, we should pick the longest substring.
                if len(short_titles) > 1:
                    debug and print(f"full_title={full_title}, short_titles={short_titles}")
                    
                    # method1. 
                    # pick the longest substring
                    longest_short_title = max(short_titles, key=len)
                    debug and print(f"longest_short_title={longest_short_title}")
                    
                    longest_short_title = longest_short_title[:30] # truncate to at most 30 characters
                    
                    # replace the title part in child_spec
                    child_spec = child_spec.replace(f'title="{full_title}"', f'title_re=".*{longest_short_title}.*"')

                    # method 2.
                    # child_spec = child_spec.replace(f'title="{full_title}",','') # remove title part entirely
            children.append(child_spec)
        return children

    def ocr(self, **opt):
        """Perform OCR on the current window using shared OCR defaults."""
        if not self.current_window:
            raise ValueError("No current window to perform OCR on.")
        return tpsup.ocrtools.ocr_window(
            self.current_window,
            language=opt.get('lang', tpsup.ocrtools.OCR_DEFAULTS['language']),
            image_path=opt.get('image_path'),
            scale=opt.get('scale', tpsup.ocrtools.OCR_DEFAULTS['scale']),
            contrast=opt.get('contrast', tpsup.ocrtools.OCR_DEFAULTS['contrast']),
            threshold=opt.get('threshold', tpsup.ocrtools.OCR_DEFAULTS['threshold']),
            wait_pattern=opt.get('wait_pattern'),
            wait_timeout=opt.get('wait_timeout', tpsup.ocrtools.OCR_DEFAULTS['wait_timeout']),
            wait_interval=opt.get('wait_interval', tpsup.ocrtools.OCR_DEFAULTS['wait_interval']),
            debug=opt.get('debug', 0),
        )

def window_matches_criteria(w, criteria: dict, debug=False) -> bool:
    """Match criteria against the complete window title and other properties.

    String comparisons and title regular expressions are case-insensitive.
    Display sanitization and truncation must not change the search itself.
    """
    try:
        title = w.window_text() or ""
    except Exception:
        title = ""

    try:
        class_name = w.class_name() or ""
    except Exception:
        class_name = ""

    try:
        process_id = w.process_id()
    except Exception:
        process_id = None

    try:
        auto_id = w.element_info.automation_id or ""
    except Exception:
        auto_id = ""

    try:
        control_type = w.element_info.control_type or ""
    except Exception:
        control_type = ""

    values = {
        "title": title,
        "class_name": class_name,
        "process_id": process_id,
        "automation_id": auto_id,
        "control_type": control_type,
    }

    for key, expected in criteria.items():
        if key == "actions":
            continue

        if key == "title_re":
            matched = re.search(str(expected), title, re.IGNORECASE) is not None
        elif key == "process_id":
            matched = process_id == int(expected)
        elif key in values:
            actual = values[key]
            matched = actual is not None and str(actual).lower() == str(expected).lower()
        else:
            continue

        if debug:
            actual = title if key == 'title_re' else values.get(key, "")
            print(f"window criteria {key}: actual={actual!r}, expected={expected!r}, matched={matched}")
        if not matched:
            return False

    return True

def clean_text(s: str, **opt) -> str:
    """
    convert all weird chars into '.' for better display.
    """
    newchar = opt.get('newchar', '.')
    max_len = opt.get('max_len', 300)
    if len(s) > max_len:
        s = s[:max_len] + "...(truncated)"

    # remove weird chars
    s = re.sub(r'[^0-9a-zA-Z \'\"\\~!@#%^&*:<>.,()\[\]{}/=\t_-]', newchar, s, flags=re.DOTALL)
    return s

# the following is for batch framework - batch.py
#
# pre_batch and post_batch are used to by batch.py to do some setup and cleanup work
# '
# known' is only available in post_batch, not in pre_batch.

def pre_batch(all_cfg, known, **opt):
    # init global variables.
    # UiaEnv class doesn't need global vars because it is Object-Oriented
    # but batch.py uses global vars to shorten code which will be eval()/exec()
    global driverEnv







    log_FileFuncLine(f"running pre_batch()")
    if all_cfg["resources"]["uia"].get('driverEnv', None) is None:
        # driverEnv is created in delayed mode
        method = all_cfg["resources"]["uia"]["driver_call"]['method']
        kwargs = all_cfg["resources"]["uia"]["driver_call"]["kwargs"]
        # driverEnv = method(**kwargs)
        driverEnv = method(**{**kwargs, **opt})
        # 'host_port' are in **opt
        all_cfg["resources"]["uia"]['driverEnv'] = driverEnv
        log_FileFuncLine(f"driverEnv is created in batch.py's delayed mode")

def post_batch(all_cfg, known, **opt):
    dryrun = opt.get('dryrun', False)
    print("")
    print("--------------------------------")

    if dryrun:
        print("dryrun, skip post_batch()")
        return
    
    print(f"running post_batch()")

    driverEnv = None
    try: 
        driverEnv = all_cfg["resources"]["uia"]["driverEnv"]
    except Exception as e:
        print(f"driverEnv is not created, skip cleanup")

    # log_FileFuncLine(f"kill chromedriver if it is still running")
    # tpsup.pstools.kill_procs(procs, **opt)

tpbatch = {
    'pre_batch': pre_batch,
    'post_batch': post_batch,
    "extra_args": {
        'humanlike': {
            "switches": ["--humanlike"],
            "default": False,
            "action": "store_true",
            "help": "add some random delay to make it more humanlike",
        },
        'explore': {
            'switches': ['-explore', '--explore'],
            'action': 'store_true',
            'default': False,
            'help': "enter explore mode at the end of the steps"
        },
    },  
    "resources": {
        "uia": {
            "method": UiaEnv,
            # "cfg": {},

            "init_resource": 0,  # delay init until first use. this logic is in batch.py
        },
    },
}


def main():
    pass

if __name__ == "__main__":
    main()

def find_window(title=None, title_re=None, process=None, pid=None,
                class_name=None, control_type=None, handle=None,
                backend="uia", timeout=10, include_own_shell=False,
                match_index=0, debug_matches=False, automation_id=None, **kwargs):
    """Find a desktop window using the same criteria matching as the find command.

    Exact string and regex title matching are case-insensitive. Shell filtering,
    retries, match selection, and direct handle lookup remain specific to this API.
    """
    import time

    exclude_alias = kwargs.pop("exclude_own_shell", None)
    if exclude_alias is not None:
        include_own_shell = not exclude_alias

    app = Application(backend=backend)
    deadline = time.monotonic() + timeout

    if handle is not None:
        app.connect(handle=int(handle))
        window = app.window(handle=int(handle))
        window.wait("visible", timeout=timeout)
        return app, window

    criteria = {key: value for key, value in {
        'title': title,
        'title_re': title_re,
        'class_name': class_name,
        'control_type': control_type,
        'automation_id': automation_id,
        'process_id': pid,
    }.items() if value is not None}
    # Keep both PID filters when callers supply both process and pid.
    try:
        process_id = int(process) if process is not None else None
    except (TypeError, ValueError):
        process_id = None
        invalid_process = True
    else:
        invalid_process = False

    while True:
        matches = []
        try:
            desktop = pywinauto.Desktop(backend=backend)
        except Exception:
            desktop = pywinauto.Desktop(backend="win32")

        for window in desktop.windows():
            try:
                if invalid_process or not window_matches_criteria(window, criteria, debug=debug_matches):
                    continue
                if process_id is not None and not window_matches_criteria(
                        window, {'process_id': process_id}, debug=debug_matches):
                    continue

                if not include_own_shell:
                    try:
                        import psutil
                        process_name = psutil.Process(window.process_id()).name().lower()
                    except Exception:
                        process_name = ""
                    if debug_matches:
                        print(f"window shell filter: process_name={process_name!r}")
                    if process_name in {"cmd.exe", "powershell.exe", "pwsh.exe", "conhost.exe", "windowsterminal.exe"}:
                        continue

                matches.append(window)
            except Exception:
                continue

        if matches:
            if match_index < 0:
                match_index = len(matches) + match_index
            if match_index < 0 or match_index >= len(matches):
                raise RuntimeError(f"Match index out of range; found {len(matches)} matching window(s)")

            window = matches[match_index]
            try:
                handle = getattr(window, "handle", None)
                handle = handle() if callable(handle) else handle
                app.connect(handle=handle)
                window = app.window(handle=handle)
            except Exception:
                pass
            return app, window

        if time.monotonic() >= deadline:
            raise TimeoutError("Window not found")
        time.sleep(0.1)
