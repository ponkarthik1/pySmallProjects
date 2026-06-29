# import modules
#print ('starting')
import uuid,os,time,sys,logging,traceback
#print ('starting')
try:
    import qrcode
    from PIL import Image
    
    def gen_qr():
        #get the arg list
        if (len(sys.argv) > 1):
            text = sys.argv[1]
        else:
            text = 'https://bookcpd.com'
        # taking image which user wants
        # in the QR code center
        #Logo_link = 'bookcpdlogosquare.jpg'
        logo_img = 'bookcpdlogo1.png'
        output_folder = 'images'
        mode = 0o777
        logo = Image.open(os.path.join(os.path.dirname(__file__),logo_img))

        output_folder = os.path.join(os.path.dirname(__file__),output_folder)
        #check if output folder exists else create it
        if not os.path.exists(output_folder):
            original_umask = os.umask(0)
            os.mkdir(output_folder,mode=mode)
            os.umask(original_umask)
        #delete old files from output folder
        time_now = time.time()
        for f in os.listdir(output_folder):
            #list files older than 1 day
            if os.stat(os.path.join(output_folder,f)).st_mtime < time_now - 1 * 86400:
                #print (f)
                os.remove(os.path.join(output_folder, f))
                
        # taking base width
        basewidth = 100
        # adjust image size
        wpercent = (basewidth/float(logo.size[0]))

        hsize = int((float(logo.size[1])*float(wpercent)))

        logo = logo.resize((basewidth, hsize), Image.ANTIALIAS)
        QRcode = qrcode.QRCode(
            error_correction=qrcode.constants.ERROR_CORRECT_H
        )

        # taking url or text
        #text = 'https://bapio.bookcpd.com/'

        # addingg URL or text to QRcode
        QRcode.add_data(text)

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
        filename = str(uuid.uuid4())+'.png'
        QRimg.save(os.path.join(output_folder,filename))
        print (filename)
        #return filename

    gen_qr()
except Exception as e:
    logging.error(traceback.format_exc())
    #print(traceback.format_exc())
