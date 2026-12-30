#!/usr/bin/env python
import os
import re
from typing import Union
import tpsup.uiatools
from pprint import pformat
import tpsup.sitetools

our_cfg = {
    'module': 'tpsup.uiatools',

    'position_args': [
        'session_name',
        'instance_count',
    ],

    'extra_args': {
        'skip_pageant_check': {'switches': ['-npg', '--skip_pageant_check'], 'action': 'store_true', 'default': False, 'help': "skip pageant.exe check"},
        'change_number': {'switches': ['-cn', '--change_number'], 'type': str, 'default': None, 'help': "Service Now CHGnumber to use for this session"},
        'change_file': {'switches': ['-cf', '--change_file'], 'type': str, 'default': None, 'help': "path to file that contains Service Now CHG number"},
        'su': {'switches': ['-su', '--switch_user'], 'type': str, 'default': None, 'help': "switch user to this user after login"},
    },

    'test_example': f'''
    {{{{prog}}}} wsl 3 -cn CHG123456
    {{{{prog}}}} wsl 3 -cf /path/to/change_file
    {{{{prog}}}} wsl 3 -cf //mynas.abc.com/myshare/change_file.txt
    {{{{prog}}}} wsl 3 -su root -cn CHG123456
    ''',

    'usage_example': f'''
    examples:
        1. test with session name wsl
            {{{{prog}}}} wsl 3
    ''',

    'show_progress': 1,

    'opt': {
        # 'humanlike': 1, # slow down a bit, more human-like
        # "browserArgs": ["--disable-notifications"],
    },
}

def code(all_cfg, known, **opt):
    # global driver

    verbose = opt.get('verbose', 0)
    if verbose:
        print(f'from code(), known ={pformat(known)}')
        print(f'from code(), opt = {pformat(opt)}')

    dryrun = opt.get('dryrun', 0)
    run_js = opt.get('js', 0)
    trap = opt.get('trap', 0)
    debug = opt.get('debug', 0)
    explore = opt.get('explore', 0)
    change_number = opt.get('change_number', None)
    change_file = opt.get('change_file', None)
    switch_user = opt.get('su', None)

    if change_file:
        with open(change_file, 'r') as f:
            change_number = f.read().strip()    
            print(f'change_number read from file: {change_number}')
            if not change_number:
                print(f'change_file is empty or invalid: {change_file}')
                exit(1)

    elif change_number:
        print(f'change_number from command line: {change_number}')
    else:
        print(f'INFO: change_number is not provided.')

    session_name = opt['session_name']
    instance_count = opt['instance_count']
    skip_pageant_check = opt.get('skip_pageant_check', 0)

    # yyyy, mm, dd = datetime.datetime.now().strftime("%Y,%m,%d").split(',')

    # get program name
    caller = opt['caller']

    # remove .new, .old from caller
    caller = caller.split('.')[0]
    print(f'caller = {caller}')
    siteEnv = tpsup.sitetools.SiteEnv(caller)
    siteEnv.load_env(debug=debug)


    # get siteenv command from env
    siteenv_command = siteEnv.get_env('siteenv_command')
    print(f'siteenv_command={siteenv_command}')

    if change_number:
        # new way uses $USERPROFILE/downloads/key.ppk 

        # check if it exists and is within 3 hours.
        key_file = os.path.join(os.environ['USERPROFILE'], 'downloads', 'key.ppk')
        if not os.path.exists(key_file):
            print(f'key file {key_file} does not exist. please download it from Service Now.')
            if not dryrun:
                exit(1)
        else:
            # check whether the key file is within 3 hours
            mtime = os.path.getmtime(key_file)
            import time
            if time.time() - mtime > 3 * 60 * 60:
                print(f'key file {key_file} is older than 3 hours. rename the file to key_old.ppk')
                # rename the old key file to key_old.ppk
                old_key_file = os.path.join(os.environ['USERPROFILE'], 'downloads', 'key_old.ppk')
                if not dryrun:
                    os.rename(key_file, old_key_file)

                print(f'please regenerate and download the key again')                       
                if not dryrun:
                    exit(1)
            else:
                print(f'key file {key_file} is valid and within 3 hours.')  
    else:
        if not skip_pageant_check:
            # old way relies on pageant.
            # check whether pageant.exe is already running. if not, we exit.
            pageant_running = tpsup.pstools.check_procs(['pageant.exe'])
            if not pageant_running:
                print(f'pageant.exe is not running. "start pageant.exe" to start it first.')
                if not dryrun:
                    exit(0)

    # steps = known['REMAININGARGS']
    steps = [
        f'start=putty -load {session_name}',

        # # wait for user to type ENTER to continue
        # 'readstdin=answer=hit ENTER to continue',

        # get the text from the putty window title
        'texts=titlevar',
    ]

    if change_number:
        steps.extend([
            # if change_number is given, this will be a jumpbox session.
            f'type=prod support' + '{ENTER}',
            'sleep=2',
            f'type={change_number}' + '{ENTER}',
            'sleep=14',
        ]),

    steps.extend([
        # normally only the first window of the same session has the original title 
        #    "... - PuTTY"
        # if we see it, it means the putty window is not yet "matured" waiting
        # for user to type the command to login.
        # we loop here until the title changes, meaning the putty window is "matured"
        # and ready for next command.

        # because "... - PuTTY" will be the title bar before and after login, we run siteenv once anyway.
        #     - if the putty is logged in (eg, by ssh key with pageant), the title not be "... - PuTTY" 
        #       and we can skip the loop.
        #     - if the putty is not logged in, the title will stay "... - PuTTY" and the loop will run 
        #       until user types the command to login, which changes the title.
        f'type={siteenv_command}' + '{ENTER}',

        'python=login_attempt=0',
        'while=exp=titlevar[0].endswith(" - PuTTY")',
        'python=login_attempt=login_attempt+1',
        'if=exp=login_attempt>5',
        'exit=1',  # if first connection failed, exit with error code 1
        'end_if',
        'sleep=2',
        f'type={siteenv_command}' + '{ENTER}',
        'texts=titlevar', # assign title text to variable titlevar
        'python=print(titlevar[0])',
        'end_while',
        'if=exp=titlevar[0].endswith(" - PuTTY")',
        'python=print("PuTTY login did not complete after 5 attempts; exiting")',
        'python=exit(1)',
        'end_if',
    ])

    if switch_user:
        steps.extend([
            f'type=su - {switch_user}' + '{ENTER}',
            'sleep=1',
            f'type={siteenv_command}' + '{ENTER}',
        ])

    steps.extend([
        # 'sleep=1',
        # f'type={siteenv_command}' + '{ENTER}',
        # 'sleep=2',

        # loop to open the rest instances without user interaction
        'python=i=1',
        f'while=exp=i<{instance_count}',
        f'start=putty -load {session_name}',
    ])

    if change_number:
        steps.extend([
            f'sleep=6',
        ])
    else:
        steps.extend([
            f'sleep=2',
        ])

    steps.extend([
        f'texts=titlevar', # assign title text to variable titlevar
        f'python=print(titlevar[0])',
        f'python=login_attempt=0',
        f'while=exp=titlevar[0].endswith(" - PuTTY") and login_attempt<5',
        f'python=login_attempt=login_attempt+1',
        f'type={siteenv_command}' + '{ENTER}',
        f'sleep=2',
        f'texts=titlevar', # assign title text to variable titlevar
        f'python=print(titlevar[0])',
        f'end_while',
        f'python=i=i+1',
    ])

    if switch_user:
        steps.extend([
            f'type=su - {switch_user}' + '{ENTER}',
            'sleep=1',
            f'type={siteenv_command}' + '{ENTER}',
        ])

    steps.extend([
        f'end_while',
        'type=paa{ENTER}',
    ]),

    print(f'steps = [')
    for step in steps:
        # we print string without pformat to make js more readable.
        step_type = type(step)
        if step_type == str:
            print(f'    "{step}",')
        elif step_type == dict:
            print(f'    {pformat(step)},')
        else:
            raise Exception(f'unknown step type={step_type}')
    print(f']')

    driverEnv: tpsup.uiatools.UiaEnv = all_cfg["resources"]["uia"]['driverEnv']
    result = driverEnv.follow(steps, **opt)
    # if explore mode, enter explore mode at the end of the steps
    if explore:
        print("enter explore mode")
        driverEnv.explore(**opt)

def parse_input_sub(input: Union[str, list], all_cfg: dict, **opt):
    return {'REMAININGARGS': input}
