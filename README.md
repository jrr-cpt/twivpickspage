# TWiV picks
Code for sorting through Microbe.TV This Week in Virology podcast science pick of the week data.

Mostly generated with Claude (Opus4.7 to start), then tweaked as needed.

Once generated, the html contains all the pick data within, so it is static. There is a latest_episode.py script that runs weekly to detect new data, the twiv_picks.py runs to collect the data, and the update.sh script updates the master csv and then the html file via make_picks_html.py.

Go to the live page at https://jrr-cpt.github.io/twivpickspage/twiv_picks.html 
