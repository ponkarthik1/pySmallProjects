from qrc import app
import qrcode
import os
from flask import request
from PIL import Image
from flask import send_file
@app.route('/')
def index():
    return 'Hello there'
@app.route('/qrcode')
def create_qr():
    # taking image which user wants
    # in the QR code center
    #Logo_link = 'bookcpdlogosquare.jpg'
    #get the text for url from the get parameter
    url_text = request.args.get('text','https://bookcpd.com')
    Logo_link = os.path.join(os.getcwd(),'bookcpdlogo1.png')
    logo = Image.open(Logo_link)
    # taking base width
    basewidth = 100

    # adjust image size
    wpercent = (basewidth/float(logo.size[0]))

    hsize = int((float(logo.size[1])*float(wpercent)))

    logo = logo.resize((basewidth, hsize), Image.ANTIALIAS)
    QRcode = qrcode.QRCode(
        error_correction=qrcode.constants.ERROR_CORRECT_H
    )

    # addingg URL or text to QRcode
    QRcode.add_data(url_text)

    # generating QR code
    QRcode.make()

    # taking color name from user
    QRcolor = 'Black'

    # adding color to QR code
    QRimg = QRcode.make_image(
        fill_color=QRcolor, back_color="white").convert('RGB')

    # set size of QR code
    pos = ((QRimg.size[0] - logo.size[0]) // 2,
           (QRimg.size[1] - logo.size[1]) // 2)
    QRimg.paste(logo, pos)

    # save the QR code generated
    QRimg.save(os.path.join(os.getcwd(),'output.png'))
    #return 'image created'
    #return ()
    return send_file(os.path.join(os.getcwd(),'output.png'),attachment_filename='python.png',as_attachment=True)
