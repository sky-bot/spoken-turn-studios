
# Test-only loopback server. Never used by the application deployment.
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'backend'), str(Path(__file__).parent)]
port = int(sys.argv[1])
os.environ['DATABASE_URL'] = 'sqlite:///' + Path(sys.argv[2]).resolve().as_posix()
os.environ['FRONTEND_ORIGIN'] = f'http://127.0.0.1:{port}'
os.environ['DEEPGRAM_API_KEY'] = ''
os.environ['OPENAI_API_KEY'] = ''

import json
import uvicorn
from fastapi.staticfiles import StaticFiles
from pytest import MonkeyPatch

import main
from booking_sessions import BookingCalls
from database import Base, configured_engine
from conversation_support import ScriptedProviders, TODAY, install
from reservations import MockReservationService

providers = ScriptedProviders([])
patch = MonkeyPatch()
install(patch, main, providers, speech=True)
patch.setattr(main, 'configured_demo_disconnect', lambda: False)
patch.setattr(main, 'configured_openai_key', lambda: '')
cases = json.loads((ROOT / 'tests/conversation/scenarios.json').read_text())

@main.app.post('/_test/scenario/{name}')
async def scenario(name: str):
    case = next(c for c in cases if c['id'] == name)
    replacement = ScriptedProviders(case['turns'])
    providers.__dict__.update(replacement.__dict__)
    main.app.state.reservations = MockReservationService(lambda: TODAY)
    main.app.state.booking_calls = BookingCalls()
    return {'scenario': name}

@main.app.get('/_test/diagnostics')
async def diagnostics():
    return {'transcripts': providers.transcripts, 'extractions': providers.extractions,
            'remaining': len(providers.turns), 'speech_cancelled': providers.speech_cancelled}

engine = configured_engine()
Base.metadata.create_all(engine)
engine.dispose()
main.app.mount('/', StaticFiles(directory=ROOT / 'front-end/dist', html=True))
uvicorn.run(main.app, host='127.0.0.1', port=port, access_log=False)
