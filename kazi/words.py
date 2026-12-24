"""Kiswahili and Sheng for the pages employees use.

English is the key, so anything missing here simply shows in English.
Sheng moves fast and differs by estate. Change these to how your team talks.
"""

LANGUAGES = {"en": "English", "sw": "Kiswahili", "sheng": "Sheng"}

WORDS = {
    # navigation
    "My day": ("Siku yangu", "Leo"),
    "My hours": ("Saa zangu", "Masaa zangu"),
    "Leave": ("Likizo", "Off"),
    "Team": ("Timu", "Squad"),
    "Log out": ("Ondoka", "Toka"),
    "Log in": ("Ingia", "Ingia"),
    "Email": ("Barua pepe", "Email"),
    "Password": ("Nenosiri", "Password"),
    "Log in to check in and to see your work for today.": (
        "Ingia ili uripoti kazini na uone kazi zako za leo.", "Ingia ucheki kazi za leo."),
    "If you do not remember your password, ask your admin for a new one.": (
        "Umesahau nenosiri? Mwombe msimamizi akubadilishie.", "Umesahau password? Ambia admin akusort."),

    # the clock
    "Check in": ("Ingia kazini", "Ingia job"),
    "Check in again": ("Ingia tena", "Ingia tena"),
    "Check out": ("Toka kazini", "Toka job"),
    "Take a break": ("Pumzika", "Chukua break"),
    "End break": ("Maliza mapumziko", "Rudi job"),
    "At work since {time}": ("Uko kazini tangu {time}", "Uko job tangu {time}"),
    "{n} min late": ("umechelewa dakika {n}", "umelate dakika {n}"),
    "You are on a break": ("Uko mapumzikoni", "Uko break"),
    "Checked out at {time}": ("Ulitoka saa {time}", "Ulitoka {time}"),
    "You start at {time}": ("Unaanza saa {time}", "Unaanza {time}"),
    "worked today": ("umefanya leo", "umepiga leo"),
    "Today is {name}. The pay for today is double.": (
        "Leo ni {name}. Kazi ya leo inalipwa mara mbili.", "Leo ni {name}. Ukipiga job leo ni pay mara mbili."),
    "Scan the code at the door": ("Changanua msimbo mlangoni", "Scan code ya mlango"),
    "or type the six digits from the door screen": ("au andika tarakimu sita", "ama andika hizo number sita"),
    "Use code": ("Tumia msimbo", "Tumia code"),

    # tasks
    "My tasks": ("Kazi zangu", "Kazi zangu"),
    "Start": ("Anza", "Anza"),
    "Continue": ("Endelea", "Endelea"),
    "Pause": ("Simamisha", "Pause"),
    "Finish": ("Maliza", "Maliza"),
    "Urgent.": ("Haraka.", "Haraka."),
    "Finished {time}": ("Imeisha {time}", "Imeisha {time}"),
    "Check in before you start a task.": ("Ingia kazini ili uanze kazi.", "Ingia job kwanza ndio uanze task."),
    "End your break before you start a task.": ("Maliza mapumziko ili uanze kazi.", "Maliza break ndio uanze task."),
    "You have no tasks now. When your admin gives you a task, you see it here.": (
        "Huna kazi kwa sasa. Kazi mpya zitaonekana hapa.", "Hakuna task saa hii. Zikikam zitakuwa hapa."),

    # extras on the day page
    "On time for {n} days in a row": ("Siku {n} mfululizo bila kuchelewa", "Siku {n} on time, hakuna kulate"),
    "Arrive on time tomorrow to start a new count": (
        "Fika kwa wakati kesho uanze mfululizo", "Kam on time kesho uanze streak"),
    "How is your work today?": ("Kazi ikoje leo?", "Job iko aje leo?"),
    "Your admin sees only the total for the week. Your name is not in it.": (
        "Bila jina. Msimamizi huona jumla ya wiki tu.", "Hakuna jina. Admin anaona total ya wiki tu."),
    "I have stress": ("Nina msongo", "Stress"),
    "Not bad": ("Hivi hivi", "Sawa tu"),
    "Good": ("Vizuri", "Poa"),
    "Very good": ("Vizuri sana", "Fiti kabisa"),
    "Are you safe?": ("Uko salama?", "Uko safe?"),
    "I am safe": ("Niko salama", "Niko safe"),
    "This week you worked {hours} in {n} days.": ("Wiki hii: {hours} kwa siku {n}.", "Wiki hii: {hours}, siku {n}."),
    "See my hours": ("Tazama saa zangu", "Cheki masaa zangu"),

    # hours and pay
    "Your pay for this month until today": ("Umepata mwezi huu", "Umemake mwezi hii"),
    "This is the amount before tax and other deductions.": ("Kabla ya kodi na makato mengine.", "Kabla ya tax na makato zingine."),
    "Last 30 days": ("Siku 30 zilizopita", "Siku 30 zimepita"),

    # leave
    "Ask for leave": ("Omba likizo", "Omba off"),
    "{n} annual leave days left this year": (
        "Siku {n} za likizo zimebaki mwaka huu", "Umebakisha siku {n} za off mwaka hii"),
    "Send request": ("Tuma ombi", "Tuma"),
    "Next public holidays": ("Sikukuu zijazo", "Holiday zinakam"),
    "Waiting": ("Inasubiri", "Inangoja"),
    "Approved": ("Imekubaliwa", "Imepita"),
    "Declined": ("Imekataliwa", "Imekataliwa"),
    "Cancel request": ("Futa ombi", "Cancel"),

    # team
    "Shout-outs": ("Pongezi", "Big up"),
    "Give a shout-out": ("Mpongeze mtu", "Mpe mtu big up"),
    "Post shout-out": ("Tuma pongezi", "Tuma big up"),
    "Away today": ("Hawapo leo", "Hawako leo"),

    # messages
    "You are checked in.": ("Umeingia kazini.", "Umeingia. Kazi njema!"),
    "You are checked out.": ("Umetoka kazini.", "Umetoka. Fika salama!"),
    "The task is finished.": ("Kazi imeisha.", "Task imeisha. Safi!"),
    "The door code is correct.": ("Msimbo umekubaliwa.", "Code iko sawa."),
    "Your request is sent.": ("Ombi limetumwa.", "Imetumwa."),
    "Your changes are saved.": ("Imehifadhiwa.", "Imesave."),
    "Scan the code at the door before you check in or check out.": ("Changanua msimbo mlangoni kwanza.", "Scan code ya mlango kwanza."),
    "The email or the password is not correct.": ("Barua pepe au nenosiri si sahihi.", "Email ama password si sawa."),
    "Thank you. No person can see which answer is yours.": (
        "Asante. Hakuna anayeona jibu lako.", "Asante. Hakuna mtu anaona ulisema nini."),
}


def speaker(lang):
    column = {"sw": 0, "sheng": 1}.get(lang)

    def t(text, **parts):
        if column is not None and text in WORDS:
            text = WORDS[text][column]
        return text.format(**parts) if parts else text
    return t
