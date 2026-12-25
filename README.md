# wsz2plexampskin
Python script which converts classic .wsz Winamp skins to the new Plexamp / Caldera Music .plexampskin format.

Usage:
`python3 wsz2plexamp.py skin.wsz [-o output_file.plexampskin] [--name "My Skin"] [--author "My name"] [--base base-2.91.wsz] [--folder]`

`--base`
specifies a complete skin the skin can borrow missing sheets from. If you're unsure, use the stock Winamp 2.91 base skin.

`--folder`
creates the skin in an unzipped folder instead.

If you don't specify a name or author, these will be taken from the original .wsz.

![Screenshot of two Classic Winamp skins running under Plexamp on Android](https://github.com/pidg/wsz2plexampskin/blob/main/w2p_screenshot.jpg?raw=true)

This script was created and QA'd using AI (Claude Opus 5.6 High), with a little manual tidying and de-Claudifying of the inline comments. Enjoy at your own risk :)
