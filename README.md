# Kazi

A time management system for Kenyan teams. People check in, take breaks, work
through their tasks and ask for leave, in English, Kiswahili or Sheng. Admins
see who's in, assign tasks, approve leave and get the month's pay worked out.

Built with Flask and SQLite. No build step.

## Run it

    bash kazi.sh start
    bash kazi.sh stop

Then open http://127.0.0.1:5050. The first visit asks you to create the admin
account. If port 5050 is taken: `KAZI_PORT=5060 bash kazi.sh start`

## Where things are

| File | What it does |
| --- | --- |
| `kazi/schema.sql` | The tables |
| `kazi/attendance.py` | The rules: check in and out, breaks, task time, lateness |
| `kazi/me.py` | Employee pages |
| `kazi/admin.py` | Admin pages |
| `kazi/leave.py`, `kazi/holidays.py` | Leave and Kenyan public holidays |
| `kazi/pay.py` | Overtime and gross pay |
| `kazi/door.py` | Door code, PIN and USSD |
| `kazi/team.py` | Shout-outs, mood, streaks, roll call |
| `kazi/headsup.py` | The "Heads up" notes on the admin page |
| `kazi/quick.py` | Reads one-line tasks |
| `kazi/templates/front.html` | The public page. `kazi/static/front.css` has its layout |
| `kazi/words.py` | Kiswahili and Sheng. Edit these to suit your team |
| `kazi/companies.py` | One database per business |
| `kazi/auth.py` | Login, first setup, passwords |
| `kazi/strip.py` | The day strip drawing |
| `kazi/clock.py` | Time zones |
| `instance/kazi.db` | Your data. Copy the whole `instance` folder to back up, with Kazi stopped |

## Door

1. Put the computer and the phones on the same Wi-Fi and run `bash kazi.sh share`.
2. Log in as admin using the "Other devices" address it prints, not 127.0.0.1.
3. Settings, Door: tick the box, save, and open the door screen on a tablet.

`share` sends passwords over your Wi-Fi without encryption. That's fine for
trying it out at home. For real use put it behind https (a host, or
`tailscale serve`) and set `KAZI_HTTPS=1`.

## Online

Kazi runs on PythonAnywhere, and Vercel gives it a nicer address.

On your computer, `bash online.sh vercel USERNAME` points `vercel/vercel.json`
at your PythonAnywhere account. In Vercel, set the root directory to `vercel`.

On PythonAnywhere:

    bash online.sh setup                              first time
    bash online.sh finish                             after adding the web app
    bash online.sh address https://kazi.vercel.app    the address people use
    bash online.sh update                             get the newest code
    bash online.sh backup                             copy the data to ~/backups
    bash online.sh companies                          who has registered
    bash online.sh reset someone@example.com          new password for a locked-out admin
    bash online.sh signup off                         stop new businesses registering

Online, anyone can register a business. Each one gets its own database file in
`instance/kazi-companies`, and `kazi/companies.py` keeps the list of who belongs
where. An email can belong to one business only.

## USSD

Kazi already speaks the format Africa's Talking uses. You need an account and a
short code there, and Kazi online. Paste the callback address from Settings.

## Offline check-in

Phones can save a check-in without a connection, but browsers only allow it
over https (or on the computer Kazi runs on). Log in once with a connection
first. Those times are marked for the admin.

## Public page

Visitors who aren't logged in see the public page at `/`. Add your WhatsApp
number in Settings to give it a demo button. Its pictures are in
`kazi/static/front`. All other pages tell search engines to stay away.

## Rules worth knowing

- Someone is late when they check in more than 10 minutes after their start
  time. Admins can change the 10.
- One task runs at a time. A break or a check-out stops it.
- A shift open for more than 16 hours counts as a forgotten check-out. It adds
  no hours until someone fills in the real time.
- Overtime is 1.5 times after the normal week (52 hours unless changed). Rest
  days and public holidays are double. Pay is gross, before any deductions.
- Annual leave uses working days only. Other leave uses calendar days.
- Idd dates and one-off holidays are added by hand once they're gazetted.
- Mood answers are stored as totals, never with a name.
- When an admin checks someone in or out, a reason is required and kept.

## Tests

    bash kazi.sh test
