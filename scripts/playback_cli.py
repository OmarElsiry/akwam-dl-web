"""Keep bulk playback checks off metered Vercel deployments by default."""
from urllib.parse import urlsplit


def parse_playback_args(parser):
    parser.add_argument(
        '--allow-vercel', action='store_true',
        help='Allow a live vercel.app check that consumes CPU and origin transfer.',
    )
    args = parser.parse_args()
    try:
        host = (urlsplit(args.site).hostname or '').rstrip('.')
    except ValueError:
        parser.error('Invalid site URL')
    if host.endswith('.vercel.app') and not args.allow_vercel:
        parser.error(
            'Playback and downloads use Vercel CPU and origin transfer. '
            'Run against http://127.0.0.1:8000 or use python media_flow_regression_check.py '
            'for offline checks. Pass --allow-vercel to opt in to a live Vercel check.'
        )
    return args
